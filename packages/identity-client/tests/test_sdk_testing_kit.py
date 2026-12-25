"""Frontdoor and Hypothesis tests for identity_client.testing offline kit (TASK-0071)."""

from __future__ import annotations

import string

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st
from identity_client import (
    Principal,
    TokenVerificationError,
    WebhookVerificationError,
    create_principal_dependency,
    require_permission,
    verify_webhook_signature,
)
from identity_client.testing import (
    LocalIssuer,
    TestPrincipal,
    create_test_issuer,
    create_test_principal_dependency,
    sign_test_webhook,
)


def _build_protected_app(issuer: LocalIssuer) -> FastAPI:
    app = FastAPI()
    verifier = issuer.verifier()
    current_principal = create_principal_dependency(verifier)

    @app.get("/items")
    async def read_items(principal: Principal = Depends(current_principal)) -> dict[str, object]:
        return {
            "sub": principal.sub,
            "email": principal.email,
            "ws_id": principal.ws_id,
            "ws_role": principal.ws_role,
            "perms": principal.perms,
        }

    @app.post(
        "/items",
        dependencies=[Depends(current_principal), Depends(require_permission("items:write"))],
    )
    async def write_item(principal: Principal = Depends(current_principal)) -> dict[str, str]:
        return {"created_by": principal.sub}

    return app


def test_offline_testing_kit_verifies_claims_and_rejects_invalid_tokens() -> None:
    issuer = create_test_issuer(issuer="https://id.offline.test", audience="new-app")
    app = _build_protected_app(issuer)
    client = TestClient(app)

    good_token = issuer.mint_token(
        sub="u-42",
        email="nina@example.test",
        ws_id="ws-1",
        ws_role="editor",
        perms=("items:write",),
    )
    ok_resp = client.get("/items", headers={"Authorization": f"Bearer {good_token}"})
    assert ok_resp.status_code == 200
    assert ok_resp.json() == {
        "sub": "u-42",
        "email": "nina@example.test",
        "ws_id": "ws-1",
        "ws_role": "editor",
        "perms": ["items:write"],
    }
    assert client.post("/items", headers={"Authorization": f"Bearer {good_token}"}).status_code == 200

    readonly_token = issuer.mint_token(sub="u-43", perms=("items:read",))
    assert (
        client.post("/items", headers={"Authorization": f"Bearer {readonly_token}"}).status_code
        == 403
    )

    expired_token = issuer.mint_token(sub="u-42", expires_in_seconds=-60)
    assert client.get("/items", headers={"Authorization": f"Bearer {expired_token}"}).status_code == 401

    wrong_aud_token = issuer.mint_token(sub="u-42", aud="other-app")
    assert client.get("/items", headers={"Authorization": f"Bearer {wrong_aud_token}"}).status_code == 401

    other_issuer = LocalIssuer(issuer="https://id.offline.test", audience="new-app")
    wrong_key_token = other_issuer.mint_token(sub="u-42")
    assert client.get("/items", headers={"Authorization": f"Bearer {wrong_key_token}"}).status_code == 401


def test_offline_key_rotation_and_webhook_signing() -> None:
    issuer = LocalIssuer()
    app = _build_protected_app(issuer)
    client = TestClient(app)

    new_kid = issuer.rotate_key("test-kid-rotated")
    assert new_kid == "test-kid-rotated"
    rotated_token = issuer.mint_token(sub="u-rot")
    resp = client.get("/items", headers={"Authorization": f"Bearer {rotated_token}"})
    assert resp.status_code == 200
    assert resp.json()["sub"] == "u-rot"

    raw_body, headers = sign_test_webhook("wh-secret", "user.updated", {"user_id": "u-rot"})
    event = verify_webhook_signature("wh-secret", raw_body, headers["X-Identity-Signature"])
    assert event.event_type == "user.updated"
    assert event.data["user_id"] == "u-rot"

    with pytest.raises(WebhookVerificationError):
        verify_webhook_signature("wh-secret", raw_body + b" ", headers["X-Identity-Signature"])


@pytest.mark.asyncio
@given(
    sub=st.text(alphabet=string.ascii_letters + string.digits + "-_", min_size=1, max_size=24),
    perm=st.text(alphabet=string.ascii_lowercase + "_:", min_size=3, max_size=20),
)
async def test_property_mint_and_verify_round_trip(sub: str, perm: str) -> None:
    issuer = LocalIssuer()
    verifier = issuer.verifier()
    token = issuer.mint_token(sub=sub, perms=(perm,))
    principal = await verifier.verify_token(token)
    assert principal.sub == sub
    assert perm in principal.perms

    tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
    with pytest.raises(TokenVerificationError):
        await verifier.verify_token(tampered)


def test_test_principal_dependency_override() -> None:
    issuer = LocalIssuer()
    app = _build_protected_app(issuer)
    # Re-create with explicit dependency override
    verifier = issuer.verifier()
    dep = create_principal_dependency(verifier)
    app2 = FastAPI()

    @app2.get("/me")
    async def read_me(p: Principal = Depends(dep)) -> dict[str, object]:
        return {"sub": p.sub, "perms": p.perms}

    app2.dependency_overrides[dep] = create_test_principal_dependency(
        TestPrincipal(sub="usr_override", perms=["items:write"])
    )
    resp = TestClient(app2).get("/me")
    assert resp.status_code == 200
    assert resp.json() == {"sub": "usr_override", "perms": ["items:write"]}
    assert app is not None
