"""Local-only /_dev/* router mounted exclusively when app_env == 'local'."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Request


def create_dev_router() -> APIRouter:
    """Create the /_dev FastAPI router for local developer sandbox inspection."""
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

    return router
