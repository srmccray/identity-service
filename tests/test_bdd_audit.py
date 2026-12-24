"""Executable pytest-bdd frontdoor scenarios for US-0006 audit & webhook outbox."""

from __future__ import annotations

import asyncio
import json
import secrets
import sqlite3
import subprocess
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import pytest
from alembic.config import Config as AlembicConfig
from fastapi import FastAPI
from fastapi.testclient import TestClient
from identity_client import verify_webhook_signature
from pytest_bdd import given, parsers, scenarios, then, when

from alembic import command as alembic_command
from composition.app import create_app
from composition.openapi_export import render_openapi_json
from core.config import Settings

REPO_ROOT = Path(__file__).resolve().parent.parent

scenarios("audit_outbox.feature")


@dataclass
class AuditScenarioContext:
    """Shared state for a single BDD scenario execution."""

    db_path: Path
    admin_key: str
    app: FastAPI
    client: TestClient
    deliveries: list[tuple[dict[str, str], bytes]] = field(default_factory=list)
    signing_secret: str = ""
    deleted_sub: str = ""
    events_response: dict = field(default_factory=dict)
    verify_response: dict = field(default_factory=dict)
    dispatch_response: dict = field(default_factory=dict)
    webhooks_list_response: dict = field(default_factory=dict)

    @property
    def admin_headers(self) -> dict[str, str]:
        return {"X-Admin-Key": self.admin_key}


@given(
    "an initialized identity-service application with admin access",
    target_fixture="ctx",
)
def initialized_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AuditScenarioContext:
    db_path = tmp_path / "bdd_audit.db"
    db_url = f"sqlite+aiosqlite:///{db_path}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    alembic_command.upgrade(AlembicConfig(str(REPO_ROOT / "alembic.ini")), "head")

    deliveries: list[tuple[dict[str, str], bytes]] = []

    def receiver(request: httpx.Request) -> httpx.Response:
        deliveries.append(
            ({k.lower(): v for k, v in request.headers.items()}, request.content)
        )
        return httpx.Response(200, json={"ok": True})

    admin_key = secrets.token_urlsafe(24)
    app = create_app(
        Settings(
            _env_file=None,
            database_url=db_url,
            admin_api_key=admin_key,
            use_null_pool=True,
        ),
        webhook_http_transport=httpx.MockTransport(receiver),
    )
    client = TestClient(app)
    return AuditScenarioContext(
        db_path=db_path,
        admin_key=admin_key,
        app=app,
        client=client,
        deliveries=deliveries,
    )


async def _append_sample_events(app: FastAPI) -> None:
    async with app.state.sessionmaker() as session:
        async with session.begin():
            svc = app.state.audit_service
            await svc.append_event(
                session,
                event_type="auth.registered",
                actor_id="u-100",
                subject_id="u-100",
                metadata={"provider": "email"},
            )
            await svc.append_event(
                session,
                event_type="auth.login",
                actor_id="u-100",
                subject_id="u-100",
                metadata={"amr": ["pwd"]},
            )
            await svc.append_event(
                session,
                event_type="token.rotated",
                actor_id="u-100",
                subject_id="u-100",
                metadata={"family": "fam-1"},
            )


@when("multiple security audit events are recorded through the audit service")
@given("a sequence of valid audit events is stored")
def record_audit_events(ctx: AuditScenarioContext) -> None:
    asyncio.run(_append_sample_events(ctx.app))


@when('the operator queries GET "/v1/audit-events" and GET "/v1/audit-events/verify"')
def query_and_verify_events(ctx: AuditScenarioContext) -> None:
    events_resp = ctx.client.get("/v1/audit-events", headers=ctx.admin_headers)
    assert events_resp.status_code == 200
    ctx.events_response = events_resp.json()

    verify_resp = ctx.client.get("/v1/audit-events/verify", headers=ctx.admin_headers)
    assert verify_resp.status_code == 200
    ctx.verify_response = verify_resp.json()


@then("all events link sequentially via SHA-256 hashes and verification succeeds")
def assert_chain_linked_and_valid(ctx: AuditScenarioContext) -> None:
    items = ctx.events_response["items"]
    assert len(items) == 3
    assert items[1]["prev_hash"] == items[0]["event_hash"]
    assert items[2]["prev_hash"] == items[1]["event_hash"]
    assert ctx.verify_response["valid"] is True
    assert ctx.verify_response["checked_count"] == 3


@when("an audit record payload is altered directly in storage")
def tamper_audit_row(ctx: AuditScenarioContext) -> None:
    with sqlite3.connect(ctx.db_path) as conn:
        conn.execute(
            "UPDATE audit_events SET metadata_json = ? WHERE seq = 2",
            ('{"amr":["forged"]}',),
        )
        conn.commit()


@when('the operator queries GET "/v1/audit-events/verify"')
def verify_events_only(ctx: AuditScenarioContext) -> None:
    resp = ctx.client.get("/v1/audit-events/verify", headers=ctx.admin_headers)
    assert resp.status_code == 200
    ctx.verify_response = resp.json()


@then("chain verification reports an invalid chain at the tampered sequence")
def assert_tamper_detected(ctx: AuditScenarioContext) -> None:
    assert ctx.verify_response["valid"] is False
    assert ctx.verify_response["broken_seq"] == 2


@given(parsers.parse('a webhook subscriber registered for "{event_type}" events'))
def register_subscriber(ctx: AuditScenarioContext, event_type: str) -> None:
    resp = ctx.client.post(
        "/v1/admin/webhooks",
        headers=ctx.admin_headers,
        json={
            "url": "https://movies.stephenmccray.com/webhooks/identity",
            "event_types": [event_type],
        },
    )
    assert resp.status_code == 201
    ctx.signing_secret = resp.json()["signing_secret"]


@when(parsers.parse('a "{event_type}" lifecycle event is enqueued inside a database transaction'))
def enqueue_lifecycle_event(ctx: AuditScenarioContext, event_type: str) -> None:
    ctx.deleted_sub = str(uuid.uuid4())

    async def _enqueue() -> None:
        async with ctx.app.state.sessionmaker() as session:
            async with session.begin():
                svc = ctx.app.state.audit_service
                await svc.append_event(
                    session,
                    event_type=event_type,
                    actor_id=ctx.deleted_sub,
                    subject_id=ctx.deleted_sub,
                )
                await svc.enqueue_webhook(
                    session,
                    event_type=event_type,
                    data={"sub": ctx.deleted_sub},
                )

    asyncio.run(_enqueue())


@when('the operator triggers POST "/v1/admin/webhooks/dispatch"')
def trigger_dispatch(ctx: AuditScenarioContext) -> None:
    resp = ctx.client.post("/v1/admin/webhooks/dispatch", headers=ctx.admin_headers)
    assert resp.status_code == 200
    ctx.dispatch_response = resp.json()


@then(parsers.parse('the subscriber receives a valid HMAC-SHA256 signed "{event_type}" webhook'))
def assert_signed_webhook_received(ctx: AuditScenarioContext, event_type: str) -> None:
    assert ctx.dispatch_response == {"attempted": 1, "delivered": 1, "failed": 0}
    assert len(ctx.deliveries) == 1
    req_headers, body = ctx.deliveries[0]
    verified = verify_webhook_signature(
        ctx.signing_secret,
        body,
        req_headers["x-identity-signature"],
    )
    assert verified.event_type == event_type
    assert verified.data["sub"] == ctx.deleted_sub


@then('listing webhooks via GET "/v1/admin/webhooks" redacts the signing secret')
def assert_webhook_secret_redacted(ctx: AuditScenarioContext) -> None:
    resp = ctx.client.get("/v1/admin/webhooks", headers=ctx.admin_headers)
    assert resp.status_code == 200
    assert ctx.signing_secret not in resp.text
    for item in resp.json()["items"]:
        assert "signing_secret" not in item


@given("the repository configuration and FastAPI application", target_fixture="infra_bdd")
def given_repo_and_app() -> dict[str, str]:
    return {}


@when("offline OpenAPI export and CDK stack checks run in CI")
def when_offline_openapi_and_cdk(infra_bdd: dict[str, str]) -> None:
    schema_a = render_openapi_json()
    schema_b = render_openapi_json()
    assert schema_a == schema_b
    infra_bdd["openapi_json"] = schema_a
    res = subprocess.run(
        ["node", "--test", str(REPO_ROOT / "infra" / "tests" / "stack.test.mjs")],
        check=True,
        capture_output=True,
        text=True,
    )
    infra_bdd["cdk_test_stdout"] = res.stdout


@then('deterministic "openapi.json" is emitted without a live database')
def then_deterministic_openapi(infra_bdd: dict[str, str]) -> None:
    parsed = json.loads(infra_bdd["openapi_json"])
    assert parsed["info"]["title"] == "Identity Service"
    assert "/.well-known/jwks.json" in parsed["paths"]
    assert "/oauth/token" in parsed["paths"]


@then(
    'the CDK stack defines S3 OAC for "portal/", CloudFront caching on "/.well-known/*", '
    "and ARM64 Python 3.13 Lambda with SSM parameters"
)
def then_cdk_stack_verified(infra_bdd: dict[str, str]) -> None:
    stack_ts = (REPO_ROOT / "infra" / "lib" / "identity-service-stack.ts").read_text(
        encoding="utf-8"
    )
    # The S3 OAC, the ARM64 container function and the /.well-known/* cache behavior
    # are platform-cdk factory output, asserted on the template in cdk-template.test.ts.
    assert 'explicitOacId: "PortalOAC"' in stack_ts
    assert '"/.well-known/*"' in stack_ts
    assert "createContainerFunction" in stack_ts
    assert 'kind: "asset"' in stack_ts
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "public.ecr.aws/lambda/python:3.13" in dockerfile
    assert "SSM_PARAMETER_PREFIX" in stack_ts
    assert "fail 0" in infra_bdd["cdk_test_stdout"]
