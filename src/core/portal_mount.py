"""Static router mounting the Hosted Login & Account Portal SPA (auth.stephenmccray.com)."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse, Response

_PORTAL_MEDIA_TYPES = {
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".svg": "image/svg+xml",
    ".json": "application/json; charset=utf-8",
}

_SPA_ROUTES = (
    "/",
    "/login",
    "/register",
    "/forgot-password",
    "/reset-password",
    "/account",
    "/workspaces",
    "/mfa-challenge",
    "/admin",
)


def default_portal_dir() -> Path:
    """Resolve the repository's portal/ directory relative to src/core/."""
    return Path(__file__).resolve().parent.parent.parent / "portal"


def create_portal_router(portal_dir: Path | None = None) -> APIRouter:
    """Construct routes serving portal/index.html and portal/assets/* safely."""
    root = (portal_dir if portal_dir is not None else default_portal_dir()).resolve()
    assets_root = (root / "assets").resolve()
    index_file = root / "index.html"
    router = APIRouter(tags=["portal"], include_in_schema=False)

    async def serve_spa_shell() -> HTMLResponse:
        if not index_file.is_file():
            raise HTTPException(status_code=404, detail="Portal UI not built.")
        return HTMLResponse(index_file.read_text(encoding="utf-8"))

    for route_path in _SPA_ROUTES:
        router.add_api_route(route_path, serve_spa_shell, methods=["GET"])

    @router.get("/assets/{asset_path:path}")
    async def serve_asset(asset_path: str) -> Response:
        candidate = (assets_root / asset_path).resolve()
        if not candidate.is_relative_to(assets_root) or not candidate.is_file():
            raise HTTPException(status_code=404, detail="Asset not found.")
        media_type = _PORTAL_MEDIA_TYPES.get(
            candidate.suffix.lower(), "application/octet-stream"
        )
        return Response(content=candidate.read_bytes(), media_type=media_type)

    return router
