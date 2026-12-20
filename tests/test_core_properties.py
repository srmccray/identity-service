"""Property-based Hypothesis tests for core RFC 7807 and RequestID invariants."""

from __future__ import annotations

import json
import secrets
import uuid

from fastapi import APIRouter
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import settings as hypothesis_settings
from hypothesis import strategies as st
from pydantic import BaseModel

from composition.app import create_app
from core.config import Settings
from core.errors import PROBLEM_MEDIA_TYPE, ValidationDomainError
from core.logging_middleware import resolve_request_id

_SAFE_HTTP_HEADER_CHARS = st.text(
    alphabet=st.characters(min_codepoint=32, max_codepoint=126),
    min_size=0,
    max_size=200,
)
_ARBITRARY_TEXT = st.text(min_size=0, max_size=250)


class _StrictInput(BaseModel):
    age: int
    username: str


@given(raw_header=_ARBITRARY_TEXT)
def test_resolve_request_id_always_returns_safe_token(raw_header: str) -> None:
    resolved = resolve_request_id(raw_header)
    assert resolved
    assert len(resolved) <= 128
    assert "\r" not in resolved
    assert "\n" not in resolved


@given(raw_header=_SAFE_HTTP_HEADER_CHARS, domain_message=_ARBITRARY_TEXT)
@hypothesis_settings(max_examples=50, deadline=None)
def test_arbitrary_request_id_and_domain_error_serialize_rfc7807(
    raw_header: str,
    domain_message: str,
) -> None:
    runtime_secret = secrets.token_urlsafe(18)
    router = APIRouter()

    @router.get("/boom")
    def trigger_domain_error() -> None:
        raise ValidationDomainError(f"{domain_message} {runtime_secret}")

    app = create_app(
        Settings(
            _env_file=None,
            database_url="sqlite+aiosqlite:///:memory:",
            admin_api_key=runtime_secret,
        ),
        routers=[router],
    )
    client = TestClient(app)

    response = client.get("/boom", headers={"X-Request-ID": raw_header})
    assert response.status_code == 422
    assert response.headers["content-type"].startswith(PROBLEM_MEDIA_TYPE)

    corr_id = response.headers["x-request-id"]
    assert corr_id
    if resolve_request_id(raw_header) == raw_header.strip() and raw_header.strip():
        assert corr_id == raw_header.strip()
    else:
        assert str(uuid.UUID(corr_id)) == corr_id

    body = response.json()
    assert set(body.keys()) >= {"type", "title", "status", "detail", "instance", "request_id"}
    assert body["status"] == 422
    assert body["request_id"] == corr_id
    assert runtime_secret not in json.dumps(body)


@given(raw_header=_SAFE_HTTP_HEADER_CHARS, invalid_username=_ARBITRARY_TEXT)
@hypothesis_settings(max_examples=50, deadline=None)
def test_arbitrary_validation_payloads_serialize_rfc7807_without_500_or_secret_leak(
    raw_header: str,
    invalid_username: str,
) -> None:
    runtime_secret = secrets.token_urlsafe(18)
    router = APIRouter()

    @router.post("/items")
    def create_item(body: _StrictInput) -> dict[str, int | str]:
        return {"age": body.age, "username": body.username}

    app = create_app(
        Settings(
            _env_file=None,
            database_url="sqlite+aiosqlite:///:memory:",
            google_client_secret=runtime_secret,
        ),
        routers=[router],
    )
    client = TestClient(app)

    response = client.post(
        "/items",
        headers={"X-Request-ID": raw_header},
        json={"age": "invalid-int", "username": f"{invalid_username}-{runtime_secret}"},
    )
    assert response.status_code == 422
    assert response.headers["content-type"].startswith(PROBLEM_MEDIA_TYPE)

    body = response.json()
    assert set(body.keys()) >= {"type", "title", "status", "detail", "instance", "request_id"}
    assert body["request_id"] == response.headers["x-request-id"]
    assert runtime_secret not in json.dumps(body)
