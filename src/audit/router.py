"""HTTP frontdoor router for audit log inspection, chain verification, and webhooks."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from audit.domain import AuditEventRecord, normalize_occurred_at
from audit.service import AuditOutboxService


class AuditEventResponse(BaseModel):
    """Serialized audit event record returned by the query API."""

    seq: int
    event_type: str
    actor_id: str | None
    subject_id: str | None
    metadata: dict[str, Any]
    occurred_at: str
    prev_hash: str
    event_hash: str


class AuditEventListResponse(BaseModel):
    """Paginated response envelope for audit event queries."""

    items: list[AuditEventResponse]
    total: int
    limit: int
    offset: int


class ChainVerificationResponse(BaseModel):
    """Response payload for GET /v1/audit-events/verify."""

    valid: bool
    checked_count: int
    broken_seq: int | None = None
    reason: str | None = None


class RegisterWebhookRequest(BaseModel):
    """Request payload for registering a webhook subscriber endpoint."""

    url: str = Field(..., min_length=1, max_length=512)
    event_types: list[str] = Field(..., min_length=1)
    signing_secret: str | None = None


class WebhookEndpointCreatedResponse(BaseModel):
    """Response payload returned once upon webhook registration."""

    id: str
    url: str
    event_types: list[str]
    is_active: bool
    created_at: str
    signing_secret: str


class WebhookEndpointResponse(BaseModel):
    """Redacted webhook endpoint metadata returned by listing endpoints."""

    id: str
    url: str
    event_types: list[str]
    is_active: bool
    created_at: str


class WebhookEndpointListResponse(BaseModel):
    """Response envelope for listing registered webhook endpoints."""

    items: list[WebhookEndpointResponse]


class WebhookDispatchResponse(BaseModel):
    """Summary counts returned by manual/scheduled outbox dispatch."""

    attempted: int
    delivered: int
    failed: int


def _serialize_record(record: AuditEventRecord) -> AuditEventResponse:
    return AuditEventResponse(
        seq=record.seq,
        event_type=record.event_type,
        actor_id=record.actor_id,
        subject_id=record.subject_id,
        metadata=record.metadata,
        occurred_at=normalize_occurred_at(record.occurred_at),
        prev_hash=record.prev_hash,
        event_hash=record.event_hash,
    )


def _resolve_service(request: Request) -> AuditOutboxService:
    svc = getattr(request.app.state, "audit_service", None)
    if isinstance(svc, AuditOutboxService):
        return svc
    return AuditOutboxService()


def create_audit_router(
    get_session: Callable[[Request], AsyncIterator[AsyncSession]],
    require_admin: Callable[..., Any],
    get_http_client: Callable[[Request], AsyncIterator[httpx.AsyncClient]],
) -> APIRouter:
    """Construct the admin-protected audit and webhook outbox APIRouter."""
    router = APIRouter(tags=["audit"])

    @router.get(
        "/v1/audit-events",
        response_model=AuditEventListResponse,
        dependencies=[Depends(require_admin)],
    )
    async def list_audit_events(
        request: Request,
        event_type: str | None = Query(default=None),
        actor_id: str | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        session: AsyncSession = Depends(get_session),
    ) -> AuditEventListResponse:
        service = _resolve_service(request)
        records, total = await service.list_events(
            session,
            event_type=event_type,
            actor_id=actor_id,
            limit=limit,
            offset=offset,
        )
        return AuditEventListResponse(
            items=[_serialize_record(item) for item in records],
            total=total,
            limit=limit,
            offset=offset,
        )

    @router.get(
        "/v1/audit-events/verify",
        response_model=ChainVerificationResponse,
        dependencies=[Depends(require_admin)],
    )
    async def verify_audit_chain(
        request: Request,
        session: AsyncSession = Depends(get_session),
    ) -> ChainVerificationResponse:
        service = _resolve_service(request)
        result = await service.verify_chain(session)
        return ChainVerificationResponse(
            valid=result.valid,
            checked_count=result.checked_count,
            broken_seq=result.broken_seq,
            reason=result.reason,
        )

    @router.post(
        "/v1/admin/webhooks",
        response_model=WebhookEndpointCreatedResponse,
        status_code=201,
        dependencies=[Depends(require_admin)],
    )
    async def register_webhook_endpoint(
        request: Request,
        payload: RegisterWebhookRequest,
        session: AsyncSession = Depends(get_session),
    ) -> WebhookEndpointCreatedResponse:
        service = _resolve_service(request)
        created = await service.register_endpoint(
            session,
            url=payload.url,
            event_types=payload.event_types,
            signing_secret=payload.signing_secret,
        )
        await session.commit()
        return WebhookEndpointCreatedResponse(**created)

    @router.get(
        "/v1/admin/webhooks",
        response_model=WebhookEndpointListResponse,
        dependencies=[Depends(require_admin)],
    )
    async def list_webhook_endpoints(
        request: Request,
        session: AsyncSession = Depends(get_session),
    ) -> WebhookEndpointListResponse:
        service = _resolve_service(request)
        items = await service.list_endpoints(session)
        return WebhookEndpointListResponse(
            items=[WebhookEndpointResponse(**item) for item in items]
        )

    @router.post(
        "/v1/admin/webhooks/dispatch",
        response_model=WebhookDispatchResponse,
        dependencies=[Depends(require_admin)],
    )
    async def dispatch_webhook_outbox(
        request: Request,
        limit: int = Query(default=50, ge=1, le=200),
        session: AsyncSession = Depends(get_session),
        http_client: httpx.AsyncClient = Depends(get_http_client),
    ) -> WebhookDispatchResponse:
        service = _resolve_service(request)
        counts = await service.dispatch_pending(session, http_client, limit=limit)
        await session.commit()
        return WebhookDispatchResponse(**counts)

    return router
