"""End-to-end integration tests for identity-client 0.2.0 and examples/reference-app (TASK-0037)."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import string
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import identity_client
from hypothesis import given
from hypothesis import strategies as st
from identity_client import sign_webhook_payload
from identity_client.testing import LocalIssuer, sign_test_webhook

from authn.pkce import verify_pkce_s256
from composition.app import create_app
from core.config import Settings
from core.database import Base

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_reference_app_module():
    path = REPO_ROOT / "examples" / "reference-app" / "app.py"
    spec = importlib.util.spec_from_file_location("reference_app_mod", path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["reference_app_mod"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_identity_client_version_and_uv_build(tmp_path: Path) -> None:
    assert identity_client.__version__ == "0.4.0"
    dist_dir = tmp_path / "dist"
    res = subprocess.run(
        ["uv", "build", "--package", "identity-client", "--out-dir", str(dist_dir)],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0
    wheels = list(dist_dir.glob("identity_client-0.4.0-*.whl"))
    sdists = list(dist_dir.glob("identity_client-0.4.0.tar.gz"))
    assert len(wheels) == 1
    assert len(sdists) == 1


def test_reference_app_full_oidc_rbac_and_webhook_contract(tmp_path: Path) -> None:
    ref_mod = _load_reference_app_module()
    admin_key = "ref-admin-key"
    webhook_secret = "ref-webhook-secret"
    issuer = "https://auth.example.test"
    client_id = "movie-ranking-web"
    redirect_uri = "https://movies.example.test/auth/callback"

    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'ref.db'}",
        admin_api_key=admin_key,
        issuer=issuer,
    )
    id_app = create_app(settings=settings, mount_portal=False)
    ref_app = ref_mod.create_reference_app(
        issuer=issuer,
        client_id=client_id,
        redirect_uri=redirect_uri,
        webhook_secret=webhook_secret,
        identity_transport=httpx.ASGITransport(app=id_app),
    )

    async def _run() -> None:
        async with id_app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async with (
            httpx.AsyncClient(transport=httpx.ASGITransport(app=id_app), base_url=issuer) as id_cli,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=ref_app),
                base_url="https://movies.example.test",
            ) as rp_cli,
        ):
            reg_client = await id_cli.post(
                "/v1/admin/clients",
                headers={"X-Admin-Key": admin_key},
                json={
                    "client_id": client_id,
                    "display_name": "Movie Ranking",
                    "redirect_uris": [redirect_uri],
                },
            )
            assert reg_client.status_code == 201

            reg_user = await id_cli.post(
                "/v1/users",
                json={"email": "priya@example.com", "password": "StrongPassword!123"},
            )
            assert reg_user.status_code == 201
            user_id = reg_user.json()["id"]

            login_resp = await id_cli.post(
                "/v1/auth/login",
                json={"email": "priya@example.com", "password": "StrongPassword!123"},
            )
            assert login_resp.status_code == 200

            # Start OIDC S256 PKCE login on reference app
            rp_login = await rp_cli.get("/login", follow_redirects=False)
            assert rp_login.status_code == 302
            auth_url = rp_login.headers["location"]
            auth_path = urlparse(auth_url).path + "?" + urlparse(auth_url).query

            auth_resp = await id_cli.get(auth_path, follow_redirects=False)
            assert auth_resp.status_code == 302
            qs = parse_qs(urlparse(auth_resp.headers["location"]).query)
            code = qs["code"][0]
            state = qs["state"][0]

            # Complete callback exchange on reference app
            cb_resp = await rp_cli.get("/auth/callback", params={"code": code, "state": state})
            assert cb_resp.status_code == 200
            token = cb_resp.json()["access_token"]
            assert cb_resp.json()["sub"] == user_id

            # Offline JWKS CurrentPrincipal verification
            me_resp = await rp_cli.get("/api/me", headers={"Authorization": f"Bearer {token}"})
            assert me_resp.status_code == 200
            assert me_resp.json()["email"] == "priya@example.com"

            # Without movies:write permission -> 403
            denied = await rp_cli.post(
                "/api/movies",
                headers={"Authorization": f"Bearer {token}"},
                json={"title": "Heat"},
            )
            assert denied.status_code == 403

            # With movies:write permission minted by keyring -> 201
            scoped_token = id_app.state.keyring.mint_access_token(
                sub=user_id,
                aud=client_id,
                email="priya@example.com",
                workspace_id="ws-1",
                ws_role="editor",
                perms=("movies:write",),
            )
            allowed = await rp_cli.post(
                "/api/movies",
                headers={"Authorization": f"Bearer {scoped_token}"},
                json={"title": "Heat"},
            )
            assert allowed.status_code == 201
            assert allowed.json()["title"] == "Heat"

            # Webhook verification: invalid sig rejected, valid user.deleted tombstones user
            payload = json.dumps(
                {
                    "event_id": "evt-1",
                    "event_type": "user.deleted",
                    "occurred_at": datetime.now(timezone.utc).isoformat(),
                    "data": {"user_id": user_id},
                }
            ).encode("utf-8")
            bad_wh = await rp_cli.post(
                "/webhooks/identity",
                content=payload,
                headers={"X-Identity-Signature": "t=1,v1=deadbeef"},
            )
            assert bad_wh.status_code == 401

            good_sig = sign_webhook_payload(webhook_secret, payload)
            good_wh = await rp_cli.post(
                "/webhooks/identity",
                content=payload,
                headers={"X-Identity-Signature": good_sig},
            )
            assert good_wh.status_code == 200
            after_del = await rp_cli.get("/api/me", headers={"Authorization": f"Bearer {token}"})
            assert after_del.status_code == 404

            # Mounted BFF /api/v1/auth/login -> /callback -> /me against real identity-service
            reg_bff = await id_cli.patch(
                f"/v1/admin/clients/{client_id}",
                headers={"X-Admin-Key": admin_key},
                json={"redirect_uris": [redirect_uri, "https://movies.example.test/api/v1/auth/callback"]},
            )
            assert reg_bff.status_code == 200
            bff_login = await rp_cli.get("/api/v1/auth/login?return_to=/library", follow_redirects=False)
            assert bff_login.status_code == 302
            bff_auth_url = bff_login.headers["location"]
            bff_auth_path = urlparse(bff_auth_url).path + "?" + urlparse(bff_auth_url).query
            bff_auth = await id_cli.get(bff_auth_path, follow_redirects=False)
            assert bff_auth.status_code == 302
            bff_qs = parse_qs(urlparse(bff_auth.headers["location"]).query)
            bff_cb = await rp_cli.get(
                "/api/v1/auth/callback",
                params={"code": bff_qs["code"][0], "state": bff_qs["state"][0]},
                follow_redirects=False,
            )
            assert bff_cb.status_code == 302
            assert bff_cb.headers["location"] == "/library"
            bff_me = await rp_cli.get("/api/v1/auth/me")
            assert bff_me.status_code == 200
            assert bff_me.json()["email"] == "priya@example.com"

        await id_app.state.engine.dispose()

    asyncio.run(_run())


def test_reference_app_offline_with_local_issuer() -> None:
    ref_mod = _load_reference_app_module()
    issuer = LocalIssuer(issuer="https://auth.offline.test", audience="movie-ranking-web")
    webhook_secret = "offline-test-secret"
    ref_app = ref_mod.create_reference_app(
        issuer=issuer.issuer,
        client_id=issuer.audience,
        redirect_uri="https://movies.offline.test/auth/callback",
        webhook_secret=webhook_secret,
        identity_transport=issuer.mock_transport(),
    )

    async def _run() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=ref_app),
            base_url="https://movies.offline.test",
        ) as rp_cli:
            token = issuer.mint_token(
                sub="u-offline-1",
                email="nina@offline.test",
                ws_id="ws-offline",
                ws_role="editor",
                perms=("movies:write",),
            )
            me_resp = await rp_cli.get("/api/me", headers={"Authorization": f"Bearer {token}"})
            assert me_resp.status_code == 200
            assert me_resp.json()["ws_id"] == "ws-offline"

            movie_resp = await rp_cli.post(
                "/api/movies",
                headers={"Authorization": f"Bearer {token}"},
                json={"title": "Dune"},
            )
            assert movie_resp.status_code == 201

            body, headers = sign_test_webhook(
                webhook_secret, "user.deleted", {"user_id": "u-offline-1"}
            )
            wh_resp = await rp_cli.post("/webhooks/identity", content=body, headers=headers)
            assert wh_resp.status_code == 200
            assert (
                await rp_cli.get("/api/me", headers={"Authorization": f"Bearer {token}"})
            ).status_code == 404

    asyncio.run(_run())


@given(st.text(alphabet=string.ascii_letters + string.digits + "-_~.", min_size=43, max_size=96))
def test_property_reference_app_pkce_s256_round_trip(verifier: str) -> None:
    ref_mod = _load_reference_app_module()
    raw_v, challenge = ref_mod.generate_pkce_pair(verifier)
    assert verify_pkce_s256(raw_v, challenge) is True
    assert verify_pkce_s256(raw_v + "x", challenge) is False
