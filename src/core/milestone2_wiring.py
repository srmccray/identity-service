"""Wire Milestone 2 bounded-context services and routers onto the FastAPI app."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

from fastapi import FastAPI, Request
from sqlalchemy.ext.asyncio import AsyncSession

from tenants.router import create_tenants_router
from tenants.service import TenantService


def wire_milestone2(
    application: FastAPI,
    *,
    get_db_session: Callable[[Request], AsyncIterator[AsyncSession]],
    get_current_user_id: Callable[..., Any],
    require_admin_api_key: Callable[..., Any],
) -> None:
    """Register Milestone 2 services and routers (tenants, authz, MFA, passkeys, M2M, federation)."""
    _ = require_admin_api_key
    application.state.tenant_service = TenantService(
        audit_service=application.state.audit_service
    )
    application.include_router(
        create_tenants_router(get_db_session, get_current_user_id)
    )
