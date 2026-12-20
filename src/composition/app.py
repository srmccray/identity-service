"""Public HTTP frontdoor for identity-service."""

from __future__ import annotations

import inspect
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from audit.router import create_audit_router
from audit.service import AuditOutboxService
from authn.cookies import PORTAL_SESSION_COOKIE, verify_csrf_double_submit
from authn.google_service import GoogleAuthService, GoogleIdTokenVerifier
from authn.keyring import Ed25519Keyring
from authn.oidc_service import OidcService
from authn.router_auth import create_auth_router
from authn.router_google import create_google_auth_router
from authn.router_oidc import create_oidc_router
from authn.router_well_known import create_well_known_router
from authn.session_service import SessionService
from composition.milestone2_wiring import wire_milestone2
from core.admin import require_admin_api_key
from core.config import Settings
from core.database import check_db_ready, create_engine_and_sessionmaker, get_db_session
from core.errors import UnauthorizedError, register_exception_handlers
from core.logging_middleware import RequestIDMiddleware
from core.portal_mount import create_portal_router, default_portal_dir
from devkit.wiring import configure_dev_features, resolve_dev_email_sender
from identity.email_port import EmailSender, SESEmailSender
from identity.external_service import ExternalIdentityService
from identity.password_service import PasswordLifecycleService, SessionRevocationPort
from identity.router import create_identity_router
from identity.router_lifecycle import create_identity_lifecycle_router
from identity.service import IdentityService

LifespanHook = Callable[[FastAPI], AbstractAsyncContextManager[None]]
BearerVerifier = Callable[[str], str | None | Awaitable[str | None]]


async def _get_webhook_http_client(request: Request) -> AsyncIterator[httpx.AsyncClient]:
    transport = getattr(request.app.state, "webhook_http_transport", None)
    async with httpx.AsyncClient(transport=transport, timeout=10.0) as client:
        yield client


def _get_keyring(request: Request) -> Ed25519Keyring:
    return request.app.state.keyring


def _get_issuer(request: Request) -> str:
    return str(request.app.state.keyring.issuer)


_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


async def _get_current_user_id(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> str:
    auth_header = request.headers.get("authorization", "")
    scheme, _, token = auth_header.partition(" ")
    if scheme.lower() == "bearer" and token.strip():
        raw_token = token.strip()
        verifier = getattr(request.app.state, "bearer_verifier", None)
        if verifier is not None:
            try:
                subject = verifier(raw_token)
                if inspect.isawaitable(subject):
                    subject = await subject
            except UnauthorizedError:
                raise
            except Exception as exc:
                raise UnauthorizedError("Invalid or expired Bearer token.") from exc
            if not isinstance(subject, str) or not subject:
                raise UnauthorizedError("Invalid or expired Bearer token.")
            return subject

        keyring = getattr(request.app.state, "keyring", None)
        verify_fn = (
            getattr(keyring, "verify_token", None)
            or getattr(keyring, "verify_access_token", None)
            if keyring is not None
            else None
        )
        if verify_fn is not None:
            try:
                claims = verify_fn(raw_token)
                subject = claims.get("sub") if isinstance(claims, dict) else getattr(claims, "sub", None)
            except Exception as exc:
                raise UnauthorizedError("Invalid or expired Bearer token.") from exc
            if isinstance(subject, str) and subject:
                return subject
            raise UnauthorizedError("Invalid or expired Bearer token.")
        raise UnauthorizedError("Bearer token verification is not configured.")

    raw_cookie = request.cookies.get(PORTAL_SESSION_COOKIE)
    session_svc: SessionService | None = getattr(request.app.state, "session_service", None)
    if raw_cookie and session_svc is not None:
        portal_session = await session_svc.resolve_portal_session(session, raw_cookie)
        if portal_session is None:
            raise UnauthorizedError("Invalid or expired portal session.")
        if request.method in _UNSAFE_METHODS:
            verify_csrf_double_submit(request)
        request.state.portal_session_id = portal_session.id
        return portal_session.user_id

    raise UnauthorizedError("Missing authentication credentials.")


def create_app(
    settings: Settings | None = None,
    *,
    routers: Sequence[APIRouter] = (),
    lifespan_hooks: Sequence[LifespanHook] = (),
    webhook_http_transport: httpx.AsyncBaseTransport | None = None,
    keyring: Ed25519Keyring | None = None,
    bearer_verifier: BearerVerifier | None = None,
    email_sender: EmailSender | None = None,
    revoke_sessions_fn: SessionRevocationPort | None = None,
    google_http_transport: httpx.AsyncBaseTransport | None = None,
    google_id_token_verifier: GoogleIdTokenVerifier | None = None,
    federation_http_transport: httpx.AsyncBaseTransport | None = None,
    mount_portal: bool = True,
    portal_dir: Path | None = None,
) -> FastAPI:
    """Construct and return the FastAPI public frontdoor application."""
    resolved_settings = settings if settings is not None else Settings()
    resolved_keyring = (
        keyring if keyring is not None else Ed25519Keyring.from_settings(resolved_settings)
    )
    engine, sessionmaker = create_engine_and_sessionmaker(resolved_settings)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            for hook in [*lifespan_hooks, *dev_hooks]:
                await stack.enter_async_context(hook(application))
            try:
                yield
            finally:
                await engine.dispose()

    application = FastAPI(
        title="Identity Service",
        version="0.1.0",
        description=(
            "Multi-tenant enterprise identity, authentication, federation, "
            "and authorization service."
        ),
        debug=resolved_settings.debug,
        lifespan=lifespan,
    )

    application.state.settings = resolved_settings
    application.state.keyring = resolved_keyring
    dev_flags, dev_hooks = configure_dev_features(application, resolved_settings)
    application.state.engine = engine
    application.state.sessionmaker = sessionmaker
    application.state.audit_service = AuditOutboxService()
    application.state.identity_service = IdentityService(
        audit_service=application.state.audit_service
    )
    application.state.external_identity_service = ExternalIdentityService(
        audit_service=application.state.audit_service
    )
    application.state.session_service = SessionService(
        audit_service=application.state.audit_service
    )
    application.state.oidc_service = OidcService(
        keyring=resolved_keyring,
        session_service=application.state.session_service,
        identity_service=application.state.identity_service,
        audit_service=application.state.audit_service,
    )
    application.state.google_service = GoogleAuthService(
        settings=resolved_settings,
        keyring=resolved_keyring,
        session_service=application.state.session_service,
        oidc_service=application.state.oidc_service,
        identity_service=application.state.identity_service,
        external_identity_service=application.state.external_identity_service,
        audit_service=application.state.audit_service,
        http_transport=google_http_transport,
        id_token_verifier=google_id_token_verifier,
    )
    if email_sender is not None:
        resolved_email_sender: EmailSender = email_sender
    elif resolved_settings.ses_source_email.strip():
        resolved_email_sender = SESEmailSender(
            region_name=resolved_settings.aws_region,
            source_email=resolved_settings.ses_source_email.strip(),
            issuer=resolved_settings.issuer,
        )
    else:
        resolved_email_sender = resolve_dev_email_sender(resolved_settings, dev_flags)
    application.state.email_sender = resolved_email_sender

    async def _default_revoke_sessions(session: AsyncSession, uid: str) -> None:
        await application.state.session_service.revoke_all_user_sessions(
            session, user_id=uid
        )

    application.state.password_service = PasswordLifecycleService(
        audit_service=application.state.audit_service,
        email_sender=resolved_email_sender,
        revoke_sessions_fn=(
            revoke_sessions_fn if revoke_sessions_fn is not None else _default_revoke_sessions
        ),
    )
    application.state.webhook_http_transport = webhook_http_transport
    application.state.bearer_verifier = bearer_verifier

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.add_middleware(RequestIDMiddleware)
    register_exception_handlers(application)

    @application.get("/healthz", tags=["system"])
    async def healthcheck(request: Request, check_db: bool = False) -> JSONResponse:
        if not check_db:
            return JSONResponse(
                status_code=200,
                content={"status": "ok", "service": "identity-service"},
            )

        is_ready = False
        try:
            session_factory = request.app.state.sessionmaker
            async with session_factory() as session:
                is_ready = await check_db_ready(session)
        except Exception:
            is_ready = False

        if not is_ready:
            return JSONResponse(
                status_code=503,
                content={
                    "status": "error",
                    "service": "identity-service",
                    "db": "unavailable",
                },
            )

        return JSONResponse(
            status_code=200,
            content={"status": "ok", "service": "identity-service", "db": "ok"},
        )

    application.include_router(
        create_well_known_router(_get_keyring, _get_issuer)
    )
    application.include_router(
        create_audit_router(
            get_db_session,
            require_admin_api_key,
            _get_webhook_http_client,
        )
    )
    application.include_router(
        create_identity_router(
            get_db_session,
            require_admin_api_key,
            _get_current_user_id,
        )
    )
    application.include_router(
        create_identity_lifecycle_router(
            get_db_session,
            _get_current_user_id,
        )
    )
    application.include_router(
        create_auth_router(get_db_session, _get_current_user_id)
    )
    application.include_router(
        create_oidc_router(
            get_db_session,
            require_admin_api_key,
            _get_current_user_id,
        )
    )
    application.include_router(
        create_google_auth_router(get_db_session, _get_current_user_id)
    )
    wire_milestone2(
        application,
        get_db_session=get_db_session,
        get_current_user_id=_get_current_user_id,
        require_admin_api_key=require_admin_api_key,
        federation_http_transport=federation_http_transport,
    )
    resolved_portal_dir = portal_dir if portal_dir is not None else default_portal_dir()
    if mount_portal and resolved_portal_dir.is_dir():
        application.include_router(create_portal_router(resolved_portal_dir))

    for router in routers:
        application.include_router(router)

    return application


app = create_app()
