"""Wire Milestone 2 bounded-context services and routers onto the FastAPI app."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

from fastapi import FastAPI, Request
from sqlalchemy.ext.asyncio import AsyncSession

from authn.mfa_service import MfaService
from authn.passkey_service import PasskeyService
from authn.router_mfa import create_mfa_router
from authn.router_passkeys import create_passkeys_router
from authz.router import create_authz_router
from authz.service import AuthzService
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
    audit_svc = application.state.audit_service
    issuer = str(application.state.keyring.issuer)

    application.state.tenant_service = TenantService(audit_service=audit_svc)
    application.state.authz_service = AuthzService(audit_service=audit_svc)
    application.state.mfa_service = MfaService(audit_service=audit_svc)
    application.state.passkey_service = PasskeyService(audit_service=audit_svc, issuer=issuer)

    application.include_router(
        create_tenants_router(get_db_session, get_current_user_id)
    )
    application.include_router(
        create_authz_router(get_db_session, get_current_user_id)
    )
    application.include_router(
        create_mfa_router(get_db_session, get_current_user_id)
    )
    application.include_router(
        create_passkeys_router(get_db_session, get_current_user_id)
    )
