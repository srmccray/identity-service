"""Blackbox frontdoor smoke test for the Identity Service HTTP entrypoint (ADR-0003)."""

from fastapi.testclient import TestClient

from composition.app import create_app


def test_healthz_frontdoor_returns_ok() -> None:
    client = TestClient(create_app())
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "identity-service"}
