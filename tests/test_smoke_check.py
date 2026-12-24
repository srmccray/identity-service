"""Unit, MockTransport, and Hypothesis tests for platform_ci.scaffold.smoke (TASK-0024, TASK-0077)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
from hypothesis import given, settings
from hypothesis import strategies as st
from platform_ci.scaffold import (
    run_smoke_checks,
    validate_healthz,
    validate_jwks,
    validate_oidc_discovery,
    validate_spa_html,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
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


def _make_fetcher(client: httpx.Client):
    def _fetch(url: str, timeout: float) -> tuple[int, dict[str, str], str]:
        resp = client.get(url, timeout=timeout)
        return resp.status_code, dict(resp.headers), resp.text

    return _fetch


def test_run_smoke_checks_passes_when_all_endpoints_healthy() -> None:
    with httpx.Client(transport=httpx.MockTransport(_healthy_handler)) as client:
        ok, results = run_smoke_checks(
            BASE,
            check_db=True,
            check_oidc=True,
            retries=1,
            retry_delay=0.0,
            fetcher=_make_fetcher(client),
        )
    assert ok is True
    assert len(results) == 4
    assert all(r.passed for r in results)


def test_run_smoke_checks_detects_broken_endpoint() -> None:
    def broken(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/.well-known/openid-configuration":
            return httpx.Response(200, json={"issuer": ""})
        return _healthy_handler(request)

    with httpx.Client(transport=httpx.MockTransport(broken)) as client:
        ok, results = run_smoke_checks(
            BASE,
            check_db=True,
            check_oidc=True,
            retries=2,
            retry_delay=0.0,
            fetcher=_make_fetcher(client),
        )
    assert ok is False
    by_name = {r.name: r for r in results}
    assert by_name["healthz"].passed is True
    assert by_name["oidc_discovery"].passed is False


def test_run_smoke_checks_fails_when_db_unhealthy() -> None:
    def db_down(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/healthz":
            return httpx.Response(503, json={"status": "error", "db": "unavailable"})
        return _healthy_handler(request)

    with httpx.Client(transport=httpx.MockTransport(db_down)) as client:
        ok, results = run_smoke_checks(
            BASE,
            check_db=True,
            check_oidc=True,
            retries=1,
            retry_delay=0.0,
            fetcher=_make_fetcher(client),
        )
    assert ok is False
    by_name = {r.name: r for r in results}
    assert by_name["healthz"].passed is False

    err = validate_healthz(200, json.dumps({"status": "ok"}), require_db=True)
    assert err is not None and "db" in err.lower()


def test_deploy_workflow_wires_reusable_serverless_smoke_check() -> None:
    wf = (REPO_ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    assert "srmccray/platform-ci/.github/workflows/reusable-deploy-serverless.yml@" in wf
    assert "smoke-base-url: https://auth.stephenmccray.com" in wf
    assert "smoke-check-db: true" in wf
    assert "smoke-check-oidc: true" in wf


@settings(max_examples=40, deadline=None)
@given(status=st.integers(min_value=100, max_value=599).filter(lambda s: s != 200))
def test_validators_reject_non_200_status_codes(status: int) -> None:
    assert validate_healthz(status, json.dumps({"status": "ok"})) is not None
    assert validate_jwks(status, json.dumps({"keys": [{}]})) is not None
    assert (
        validate_oidc_discovery(
            status,
            json.dumps(
                {
                    "issuer": BASE,
                    "jwks_uri": f"{BASE}/j",
                    "authorization_endpoint": f"{BASE}/a",
                    "token_endpoint": f"{BASE}/t",
                }
            ),
        )
        is not None
    )
    assert validate_spa_html(status, "<html></html>") is not None


@settings(max_examples=40, deadline=None)
@given(
    garbage=st.text(max_size=60).filter(
        lambda s: "<html" not in s.lower() and "<!doctype html" not in s.lower()
    )
)
def test_validators_reject_malformed_payloads(garbage: str) -> None:
    assert validate_spa_html(200, garbage) is not None
    assert validate_jwks(200, json.dumps({"keys": []})) is not None
    assert validate_oidc_discovery(200, json.dumps({"issuer": BASE})) is not None
