"""Local-only /_dev/* router mounted exclusively when app_env == 'local'."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from authn.cookies import set_portal_cookies
from core.database import get_db_session
from core.errors import BadRequestError, NotFoundError
from devkit.mailbox import extract_mailbox_messages
from devkit.tokens import load_seed_credentials, resolve_user_seed_record
from devkit.webhooks import (
    append_delivery_record,
    read_delivery_records,
    verify_against_any_secret,
)
from identity.models import UserModel


def _safe_local_next(next_url: str | None) -> str | None:
    if next_url is None or not next_url.strip():
        return None
    candidate = next_url.strip()
    if candidate.startswith("/") and not candidate.startswith("//"):
        return candidate
    raise BadRequestError("next must be a relative path starting with '/'.")


def create_dev_router() -> APIRouter:
    """Create the /_dev FastAPI router for local developer sandbox workflows."""
    router = APIRouter(prefix="/_dev", tags=["devkit"])

    @router.get("/status")
    async def dev_status(request: Request) -> dict[str, Any]:
        settings = request.app.state.settings
        keyring = request.app.state.keyring
        flags = request.app.state.dev_features
        return {
            "app_env": settings.app_env,
            "issuer": keyring.issuer,
            "active_kid": keyring.active_kid,
            "features": asdict(flags),
        }

    @router.api_route("/login-as", methods=["GET", "POST"])
    async def dev_login_as(
        request: Request,
        user: str = Query(..., min_length=1),
        next: str | None = Query(default=None),
        session: AsyncSession = Depends(get_db_session),
    ) -> Response:
        """Issue a portal session for a seeded alias or user email in local mode."""
        target_email = user.strip().lower()
        local_dir: Path | None = getattr(request.app.state, "dev_local_dir", None)
        if local_dir is not None:
            record = resolve_user_seed_record(load_seed_credentials(local_dir), user)
            if record and record.get("email"):
                target_email = str(record["email"]).lower()

        row = (
            await session.execute(select(UserModel).where(UserModel.email == target_email))
        ).scalar_one_or_none()
        if row is None or not row.is_active:
            raise NotFoundError(f"User {user!r} not found.")

        raw_portal, _portal = await request.app.state.session_service.create_portal_session(
            session, user_id=row.id, amr=("pwd",)
        )
        await session.commit()

        safe_next = _safe_local_next(next)
        response: Response
        if safe_next is not None:
            response = RedirectResponse(url=safe_next, status_code=302)
        else:
            response = JSONResponse(
                status_code=200,
                content={"user_id": row.id, "email": row.email, "impersonated": True},
            )
        set_portal_cookies(
            response,
            session_token=raw_portal,
            secure=bool(request.app.state.settings.cookie_secure),
        )
        return response

    @router.get("/mailbox")
    async def dev_mailbox_list(request: Request) -> dict[str, Any]:
        messages = extract_mailbox_messages(
            request.app.state.email_sender,
            issuer=str(request.app.state.keyring.issuer),
        )
        return {"items": messages, "count": len(messages)}

    @router.get("/mailbox/latest")
    async def dev_mailbox_latest(request: Request) -> dict[str, Any]:
        messages = extract_mailbox_messages(
            request.app.state.email_sender,
            issuer=str(request.app.state.keyring.issuer),
        )
        if not messages:
            raise NotFoundError("Dev mailbox is empty.")
        return messages[-1]

    @router.post("/webhooks/echo")
    async def dev_webhooks_echo(request: Request) -> JSONResponse:
        raw_body = await request.body()
        sig = request.headers.get("X-Identity-Signature", "")
        secrets_pool: list[str] = list(
            getattr(request.app.state, "dev_webhook_secrets", [])
        )
        local_dir: Path | None = getattr(request.app.state, "dev_local_dir", None)
        if local_dir is not None:
            creds = load_seed_credentials(local_dir)
            for item in (creds.get("webhooks") or {}).values():
                if isinstance(item, dict) and item.get("signing_secret"):
                    secrets_pool.append(str(item["signing_secret"]))

        ok, result = verify_against_any_secret(secrets_pool, raw_body, sig)
        if not ok:
            return JSONResponse(status_code=401, content=result)

        echo_events: list[dict[str, Any]] = getattr(
            request.app.state, "dev_webhook_echo_events", []
        )
        entry = {
            "kind": "echo",
            "received_at": datetime.now(timezone.utc).isoformat(),
            **result,
        }
        echo_events.append(entry)
        append_delivery_record(
            getattr(request.app.state, "dev_webhook_log_path", None),
            entry,
        )
        return JSONResponse(status_code=200, content=entry)

    @router.get("/webhooks/deliveries")
    async def dev_webhooks_deliveries(
        request: Request,
        limit: int = Query(default=50, ge=1, le=200),
    ) -> dict[str, Any]:
        log_path: Path | None = getattr(request.app.state, "dev_webhook_log_path", None)
        items = read_delivery_records(log_path, limit=limit)
        if not items:
            echo_events: list[dict[str, Any]] = getattr(
                request.app.state, "dev_webhook_echo_events", []
            )
            items = echo_events[-limit:]
        return {"items": items, "count": len(items)}

    return router
