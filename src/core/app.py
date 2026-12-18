"""Public HTTP frontdoor for identity-service."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from core.config import Settings
from core.database import check_db_ready, create_engine_and_sessionmaker
from core.errors import register_exception_handlers
from core.logging_middleware import RequestIDMiddleware

LifespanHook = Callable[[FastAPI], AbstractAsyncContextManager[None]]


def create_app(
    settings: Settings | None = None,
    *,
    routers: Sequence[APIRouter] = (),
    lifespan_hooks: Sequence[LifespanHook] = (),
) -> FastAPI:
    """Construct and return the FastAPI public frontdoor application."""
    resolved_settings = settings if settings is not None else Settings()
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
    application.state.engine = engine
    application.state.sessionmaker = sessionmaker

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

    for router in routers:
        application.include_router(router)

    return application


app = create_app()
