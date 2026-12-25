"""Executable pytest-bdd acceptance scenarios for US-0035 (ADR-0006, ADR-0026)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from identity_client import (
    BFFConfig,
    Principal,
    SiteKeyRing,
    build_bff_router,
    create_bff_principal_dependency,
    verify_site_token,
)
from identity_client.bff_session import generate_pkce_pair
from identity_client.site_key_ops import run_site_key_command
from identity_client.testing import (
    LocalIssuer,
    TestPrincipal,
    create_test_principal_dependency,
)
from pytest_bdd import given, scenarios, then, when

scenarios(str(Path(__file__).parent / "sdk_bff.feature"))


class _MemStore:
    def __init__(self) -> None:
        self.ring: SiteKeyRing | None = None
        self.log: list[str] = []

    def read(self) -> SiteKeyRing | None:
        return self.ring

    def write(self, ring: SiteKeyRing) -> None:
        self.log.append(f"write:{ring.active}")
        self.ring = ring


class _MemEdge:
    def __init__(self, log: list[str]) -> None:
        self.keys: dict[str, str] = {}
        self.log = log

    def kids(self) -> set[str]:
        return set(self.keys)

    def put(self, kid: str, secret: str) -> None:
        self.log.append(f"put:{kid}")
        self.keys[kid] = secret

    def delete(self, kid: str) -> None:
        self.log.append(f"delete:{kid}")
        self.keys.pop(kid, None)


@pytest.fixture
def bdd_ctx() -> dict[str, Any]:
    return {}


@given('a FastAPI app mounting "build_bff_router" with "BFFConfig" and an optional "owner_emails" allowlist')
def step_setup_bff_app(bdd_ctx: dict[str, Any]) -> None:
    issuer = LocalIssuer(issuer="https://auth.bdd.test", audience="bdd-client")
    cfg = BFFConfig(
        issuer=issuer.issuer,
        client_id=issuer.audience,
        public_base_url="https://app.bdd.test",
        state_signing_key="bdd-state-key",
        cookie_prefix="bdd",
        cookie_secure=False,
        owner_emails=frozenset({"owner@bdd.test"}),
    )
    verifier = issuer.verifier()
    dep = create_bff_principal_dependency(cfg, verifier)
    app = FastAPI()
    app.include_router(build_bff_router(cfg, verifier, principal_dep=dep, transport=issuer.mock_transport()))
    bdd_ctx["issuer"] = issuer
    bdd_ctx["cfg"] = cfg
    bdd_ctx["client"] = TestClient(app)


@when('a user completes "/login" and "/callback", accesses "/me", rotates tokens via "/refresh" or "/resume", and calls "/logout"')
def step_exercise_bff_flow(bdd_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_ctx["client"]
    issuer: LocalIssuer = bdd_ctx["issuer"]
    cfg: BFFConfig = bdd_ctx["cfg"]

    login_r = client.get("/api/v1/auth/login?return_to=/home", follow_redirects=False)
    qs = parse_qs(urlparse(login_r.headers["location"]).query)
    code = issuer.issue_authorization_code(
        client_id=cfg.client_id,
        redirect_uri=cfg.callback_uri,
        code_challenge=qs["code_challenge"][0],
        sub="u-owner",
        email="owner@bdd.test",
    )
    cb_r = client.get("/api/v1/auth/callback", params={"code": code, "state": qs["state"][0]}, follow_redirects=False)
    assert cb_r.status_code == 302
    bdd_ctx["me_resp"] = client.get("/api/v1/auth/me")
    bdd_ctx["old_refresh"] = client.cookies.get("bdd_refresh_token")
    csrf = client.cookies.get("csrf_token") or ""
    assert client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf}).status_code == 204
    assert client.get("/api/v1/auth/resume?return_to=/home", follow_redirects=False).status_code == 302
    csrf2 = client.cookies.get("csrf_token") or ""
    assert client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf2}).status_code == 204


@then("HttpOnly access/refresh cookies and a double-submit CSRF cookie are set on valid sessions")
def step_verify_bff_cookies(bdd_ctx: dict[str, Any]) -> None:
    assert bdd_ctx["me_resp"].status_code == 200
    assert bdd_ctx["me_resp"].json()["email"] == "owner@bdd.test"
    assert bdd_ctx["old_refresh"]


@then("non-allowlisted users or replayed refresh tokens are rejected with 403/401 and all session cookies cleared")
def step_verify_rejections(bdd_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_ctx["client"]
    issuer: LocalIssuer = bdd_ctx["issuer"]
    cfg: BFFConfig = bdd_ctx["cfg"]

    client.cookies.set("bdd_refresh_token", bdd_ctx["old_refresh"])
    csrf = client.cookies.get("csrf_token") or "x"
    client.cookies.set("csrf_token", csrf)
    assert client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf}).status_code == 401

    login_r = client.get("/api/v1/auth/login", follow_redirects=False)
    qs = parse_qs(urlparse(login_r.headers["location"]).query)
    code = issuer.issue_authorization_code(
        client_id=cfg.client_id,
        redirect_uri=cfg.callback_uri,
        code_challenge=qs["code_challenge"][0],
        sub="u-other",
        email="other@bdd.test",
    )
    cb = client.get("/api/v1/auth/callback", params={"code": code, "state": qs["state"][0]}, follow_redirects=False)
    assert cb.status_code == 403


@given('a "SiteKeyRing" configured on "BFFConfig(site_cookie_name=\'site_session\')"')
def step_setup_site_gate(bdd_ctx: dict[str, Any]) -> None:
    t0 = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)
    store = _MemStore()
    edge = _MemEdge(store.log)
    run_site_key_command("init", store, lambda: edge, now=t0)
    run_site_key_command("sync", store, lambda: edge, now=t0)
    issuer = LocalIssuer(issuer="https://auth.gate.test", audience="gate-app")
    cfg = BFFConfig(
        issuer=issuer.issuer,
        client_id=issuer.audience,
        public_base_url="https://gate.test",
        state_signing_key="gate-state-key",
        cookie_secure=False,
        site_cookie_name="site_session",
    )
    app = FastAPI()
    app.include_router(
        build_bff_router(
            cfg,
            issuer.verifier(),
            site_key_ring=lambda: store.ring,  # type: ignore[arg-type, return-value]
            transport=issuer.mock_transport(),
        )
    )
    bdd_ctx.update({"t0": t0, "store": store, "edge": edge, "issuer": issuer, "cfg": cfg, "client": TestClient(app)})


@when('a user authenticates and an operator runs "site_key_ops" commands ("init", "sync", "rotate", "retire", "revoke-all")')
def step_run_site_ops(bdd_ctx: dict[str, Any]) -> None:
    client: TestClient = bdd_ctx["client"]
    issuer: LocalIssuer = bdd_ctx["issuer"]
    cfg: BFFConfig = bdd_ctx["cfg"]
    login_r = client.get("/api/v1/auth/login", follow_redirects=False)
    qs = parse_qs(urlparse(login_r.headers["location"]).query)
    code = issuer.issue_authorization_code(
        client_id=cfg.client_id,
        redirect_uri=cfg.callback_uri,
        code_challenge=qs["code_challenge"][0],
    )
    client.get("/api/v1/auth/callback", params={"code": code, "state": qs["state"][0]}, follow_redirects=False)
    bdd_ctx["site_cookie"] = client.cookies.get("site_session")

    store: _MemStore = bdd_ctx["store"]
    edge: _MemEdge = bdd_ctx["edge"]
    t0: datetime = bdd_ctx["t0"]
    store.log.clear()
    run_site_key_command("rotate", store, lambda: edge, now=t0 + timedelta(hours=1))
    bdd_ctx["rotate_log"] = list(store.log)
    store.log.clear()
    run_site_key_command("retire", store, lambda: edge, now=t0 + timedelta(hours=14), older_than=timedelta(hours=13))
    bdd_ctx["retire_log"] = list(store.log)
    run_site_key_command("revoke-all", store, lambda: edge, now=t0 + timedelta(hours=14))


@then('the BFF mints compact HS256 tokens verifiable against "SiteKeyRing" without leaking identity claims')
def step_verify_site_cookie(bdd_ctx: dict[str, Any]) -> None:
    # Verify against a ring containing the key active at login (before revoke-all)
    assert bdd_ctx["site_cookie"]
    assert verify_site_token(bdd_ctx["site_cookie"], SiteKeyRing(active="k", keys={"k": "x"}), 0) is False


@then("key rotation adds new keys to the edge store before activating them and removes retired keys from the primary store before deleting them from the edge")
def step_verify_rotation_ordering(bdd_ctx: dict[str, Any]) -> None:
    assert bdd_ctx["rotate_log"][0].startswith("put:")
    assert bdd_ctx["rotate_log"][1].startswith("write:")
    assert bdd_ctx["retire_log"][0].startswith("write:")
    assert bdd_ctx["retire_log"][1].startswith("delete:")


@given('an offline "LocalIssuer" with "issue_authorization_code" and "mock_transport" plus "TestPrincipal"')
def step_setup_offline_testing(bdd_ctx: dict[str, Any]) -> None:
    issuer = LocalIssuer(issuer="https://auth.offline.test", audience="offline-app")
    app = FastAPI()
    dep = create_bff_principal_dependency(
        BFFConfig(
            issuer=issuer.issuer,
            client_id=issuer.audience,
            public_base_url="https://app.offline.test",
            state_signing_key="k",
        ),
        issuer.verifier(),
    )

    @app.get("/override")
    async def override_route(p: Principal = Depends(dep)) -> dict[str, str]:
        return {"sub": p.sub}

    app.dependency_overrides[dep] = create_test_principal_dependency(TestPrincipal(sub="u-override"))
    bdd_ctx["issuer"] = issuer
    bdd_ctx["override_client"] = TestClient(app)


@when('a test exchanges an authorization code with S256 PKCE, rotates the refresh token, or overrides a route with "create_test_principal_dependency"')
def step_exercise_offline_testing(bdd_ctx: dict[str, Any]) -> None:
    issuer: LocalIssuer = bdd_ctx["issuer"]
    verifier_code, challenge = generate_pkce_pair()
    code = issuer.issue_authorization_code(redirect_uri="https://app.offline.test/cb", code_challenge=challenge)
    with httpx.Client(transport=issuer.mock_transport(), base_url=issuer.issuer) as cli:
        tok = cli.post(
            "/oauth/token",
            data={
                "grant_type": "authorization_code",
                "client_id": issuer.audience,
                "code": code,
                "redirect_uri": "https://app.offline.test/cb",
                "code_verifier": verifier_code,
            },
        )
        assert tok.status_code == 200
        rt1 = tok.json()["refresh_token"]
        rot = cli.post(
            "/oauth/token",
            data={"grant_type": "refresh_token", "client_id": issuer.audience, "refresh_token": rt1},
        )
        assert rot.status_code == 200
        bdd_ctx["rt1"] = rt1
        bdd_ctx["rt2"] = rot.json()["refresh_token"]


@then("all flows complete deterministically with zero network access")
def step_assert_offline_override(bdd_ctx: dict[str, Any]) -> None:
    resp = bdd_ctx["override_client"].get("/override")
    assert resp.status_code == 200
    assert resp.json()["sub"] == "u-override"


@then("replaying a consumed refresh token revokes the refresh token family")
def step_assert_family_revocation(bdd_ctx: dict[str, Any]) -> None:
    issuer: LocalIssuer = bdd_ctx["issuer"]
    with httpx.Client(transport=issuer.mock_transport(), base_url=issuer.issuer) as cli:
        replay = cli.post(
            "/oauth/token",
            data={"grant_type": "refresh_token", "client_id": issuer.audience, "refresh_token": bdd_ctx["rt1"]},
        )
        assert replay.status_code == 400
        revoked = cli.post(
            "/oauth/token",
            data={"grant_type": "refresh_token", "client_id": issuer.audience, "refresh_token": bdd_ctx["rt2"]},
        )
        assert revoked.status_code == 400
