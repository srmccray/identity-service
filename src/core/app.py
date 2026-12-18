"""Public HTTP frontdoor for identity-service."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager

import httpx
from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from audit.router import create_audit_router
from audit.service import AuditOutboxService
from authn.keyring import Ed25519Keyring
from authn.router_well_known import create_well_known_router
from core.admin import require_admin_api_key
from core.config import Settings
from core.database import check_db_ready, create_engine_and_sessionmaker, get_db_session
from core.errors import register_exception_handlers
from core.logging_middleware import RequestIDMiddleware

LifespanHook = Callable[[FastAPI], AbstractAsyncContextManager[None]]


async def _get_webhook_http_client(request: Request) -> AsyncIterator[httpx.AsyncClient]:
    transport = getattr(request.app.state, "webhook_http_transport", None)
    async with httpx.AsyncClient(transport=transport, timeout=10.0) as client:
        yield client


def _get_keyring(request: Request) -> Ed25519Keyring:
    return request.app.state.keyring


def _get_issuer(request: Request) -> str:
    return str(request.app.state.keyring.issuer)


def create_app(
    settings: Settings | None = None,
    *,
    routers: Sequence[APIRouter] = (),
    lifespan_hooks: Sequence[LifespanHook] = (),
    webhook_http_transport: httpx.AsyncBaseTransport | None = None,
    keyring: Ed25519Keyring | None = None,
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
            for hook in lifespan_hooks:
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
    application.state.engine = engine
    application.state.sessionmaker = sessionmaker
    application.state.audit_service = AuditOutboxService()
    application.state.webhook_http_transport = webhook_http_transport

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

    for router in routers:
        application.include_router(router)

    return application


app = create_app()
