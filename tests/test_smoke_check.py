"""Unit, MockTransport, and Hypothesis tests for scripts/smoke_check.py (TASK-0024)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
from hypothesis import given, settings
from hypothesis import strategies as st

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import smoke_check  # noqa: E402

BASE = "https://auth.stephenmccray.com"


def _healthy_handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/healthz":
        payload: dict[str, str] = {"status": "ok", "service": "identity-service"}
        if request.url.params.get("check_db") == "true":
            payload["db"] = "ok"
        return httpx.Response(200, json=payload)
    if path == "/.well-known/jwks.json":
        return httpx.Response(200, json={"keys": [{"kty": "OKP", "crv": "Ed25519", "kid": "k1"}]})
    if path == "/.well-known/openid-configuration":
        return httpx.Response(
            200,
            json={
                "issuer": BASE,
                "jwks_uri": f"{BASE}/.well-known/jwks.json",
                "authorization_endpoint": f"{BASE}/oauth/authorize",
                "token_endpoint": f"{BASE}/oauth/token",
            },
        )
    if path == "/":
        return httpx.Response(200, text="<!DOCTYPE html><html><body>Portal</body></html>")
    return httpx.Response(404, text="not found")


def test_run_smoke_checks_passes_when_all_endpoints_healthy() -> None:
    with httpx.Client(transport=httpx.MockTransport(_healthy_handler)) as client:
        results = smoke_check.run_smoke_checks(BASE, retries=1, retry_delay=0, client=client)
    assert len(results) == 4
    assert all(r.ok for r in results)


def test_run_smoke_checks_detects_broken_endpoint() -> None:
    def broken(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/.well-known/openid-configuration":
            return httpx.Response(200, json={"issuer": "https://wrong.example.com"})
        return _healthy_handler(request)

    with httpx.Client(transport=httpx.MockTransport(broken)) as client:
        results = smoke_check.run_smoke_checks(BASE, retries=2, retry_delay=0, client=client)
    by_path = {r.path: r for r in results}
    assert by_path["/healthz?check_db=true"].ok is True
    assert by_path["/.well-known/openid-configuration"].ok is False
    assert "issuer mismatch" in by_path["/.well-known/openid-configuration"].detail


def test_run_smoke_checks_fails_when_db_unhealthy() -> None:
    def db_down(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/healthz":
            return httpx.Response(503, json={"status": "error", "db": "unavailable"})
        return _healthy_handler(request)

    with httpx.Client(transport=httpx.MockTransport(db_down)) as client:
        results = smoke_check.run_smoke_checks(BASE, retries=1, retry_delay=0, client=client)
    by_path = {r.path: r for r in results}
    assert by_path["/healthz?check_db=true"].ok is False

    ok, detail = smoke_check.validate_healthz(
        200, json.dumps({"status": "ok"}), require_db=True
    )
    assert ok is False
    assert "database readiness failed" in detail


def test_deploy_workflow_wires_alias_promotion_and_rollback() -> None:
    wf = (REPO_ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    assert "scripts/smoke_check.py" in wf
    assert "get-alias" in wf
    assert "update-alias" in wf
    assert "create-alias" in wf
    assert "PREV_VERSION" in wf
    assert "NEW_VERSION" in wf


@settings(max_examples=40, deadline=None)
@given(status=st.integers(min_value=100, max_value=599).filter(lambda s: s != 200))
def test_validators_reject_non_200_status_codes(status: int) -> None:
    assert smoke_check.validate_healthz(status, json.dumps({"status": "ok"}))[0] is False
    assert smoke_check.validate_jwks(status, json.dumps({"keys": [{}]}))[0] is False
    assert (
        smoke_check.validate_oidc_discovery(
            status,
            json.dumps(
                {
                    "issuer": BASE,
                    "jwks_uri": f"{BASE}/j",
                    "authorization_endpoint": f"{BASE}/a",
                    "token_endpoint": f"{BASE}/t",
                }
            ),
            BASE,
        )[0]
        is False
    )
    assert smoke_check.validate_portal_html(status, "<html></html>")[0] is False


@settings(max_examples=40, deadline=None)
@given(garbage=st.text(max_size=60).filter(lambda s: "<html" not in s.lower() and "<!doctype html" not in s.lower()))
def test_validators_reject_malformed_payloads(garbage: str) -> None:
    assert smoke_check.validate_portal_html(200, garbage)[0] is False
    assert smoke_check.validate_jwks(200, json.dumps({"keys": []}))[0] is False
    assert (
        smoke_check.validate_oidc_discovery(
            200,
            json.dumps({"issuer": "https://other.example", "jwks_uri": "x"}),
            BASE,
        )[0]
        is False
    )
