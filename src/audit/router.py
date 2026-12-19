"""HTTP frontdoor router for audit log inspection, chain verification, and webhooks."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from datetime import datetime
from typing import Any, Literal

import httpx
from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from audit.domain import AuditEventRecord, normalize_occurred_at
from audit.service import AuditOutboxService
from audit.webhook_admin import (
    delete_webhook_endpoint,
    list_webhook_outbox,
    replay_webhook_outbox_item,
    update_webhook_endpoint,
)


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


class UpdateWebhookRequest(BaseModel):
    """Request payload for PATCH /v1/admin/webhooks/{endpoint_id}."""

    url: str | None = Field(default=None, min_length=1, max_length=512)
    event_types: list[str] | None = None
    is_active: bool | None = None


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
        subject_id: str | None = Query(default=None),
        since: datetime | None = Query(default=None),
        until: datetime | None = Query(default=None),
        order: Literal["asc", "desc"] = Query(default="asc"),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        session: AsyncSession = Depends(get_session),
    ) -> AuditEventListResponse:
        service = _resolve_service(request)
        records, total = await service.list_events(
            session,
            event_type=event_type,
            actor_id=actor_id,
            subject_id=subject_id,
            since=since,
            until=until,
            order=order,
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

    @router.patch(
        "/v1/admin/webhooks/{endpoint_id}",
        response_model=WebhookEndpointResponse,
        dependencies=[Depends(require_admin)],
    )
    async def update_webhook(
        endpoint_id: str,
        payload: UpdateWebhookRequest,
        session: AsyncSession = Depends(get_session),
    ) -> WebhookEndpointResponse:
        updated = await update_webhook_endpoint(
            session,
            endpoint_id=endpoint_id,
            url=payload.url,
            event_types=payload.event_types,
            is_active=payload.is_active,
        )
        await session.commit()
        return WebhookEndpointResponse(**updated)

    @router.delete(
        "/v1/admin/webhooks/{endpoint_id}",
        status_code=204,
        dependencies=[Depends(require_admin)],
    )
    async def delete_webhook(
        endpoint_id: str,
        session: AsyncSession = Depends(get_session),
    ) -> Response:
        await delete_webhook_endpoint(session, endpoint_id=endpoint_id)
        await session.commit()
        return Response(status_code=204)

    @router.get(
        "/v1/admin/webhooks/outbox",
        dependencies=[Depends(require_admin)],
    )
    async def list_outbox_entries(
        status: str | None = Query(default=None),
        endpoint_id: str | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        items, total = await list_webhook_outbox(
            session,
            status=status,
            endpoint_id=endpoint_id,
            limit=limit,
            offset=offset,
        )
        return {"items": items, "total": total, "limit": limit, "offset": offset}

    @router.post(
        "/v1/admin/webhooks/outbox/{outbox_id}/replay",
        dependencies=[Depends(require_admin)],
    )
    async def replay_outbox_entry(
        outbox_id: str,
        request: Request,
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        service = _resolve_service(request)
        item = await replay_webhook_outbox_item(
            session,
            outbox_id=outbox_id,
            audit_service=service,
        )
        await session.commit()
        return item

    return router
