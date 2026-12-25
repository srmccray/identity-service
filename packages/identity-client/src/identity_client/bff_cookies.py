"""Configuration, cookie helpers, and principal dependencies for the Stateless Cookie BFF."""

from __future__ import annotations

import re
import secrets
from collections.abc import Awaitable, Callable

from fastapi import HTTPException, Request, Response, Security, status
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyCookie
from pydantic import BaseModel, Field, model_validator

from identity_client.bff_session import (
    DEFAULT_CSRF_COOKIE_NAME,
    DEFAULT_CSRF_HEADER_NAME,
    DEFAULT_STATE_TTL_SECONDS,
    is_owner_email,
)
from identity_client.fastapi_dep import create_principal_dependency
from identity_client.models import Principal
from identity_client.site_gate import DEFAULT_SITE_TTL_SECONDS
from identity_client.verifier import JWTVerifier

_PREFIX_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_PROBLEM_JSON = "application/problem+json"

PrincipalDep = Callable[..., Awaitable[Principal]]
PrincipalPolicy = Callable[[Principal], bool]


class BFFUserResponse(BaseModel):
    """Typed response returned by ``GET <auth_prefix>/me``."""

    sub: str
    email: str | None = None
    roles: list[str] = Field(default_factory=list)
    ws_id: str | None = None
    ws_role: str | None = None
    perms: list[str] = Field(default_factory=list)


class BFFConfig(BaseModel):
    """Configuration for the Stateless Cookie BFF router and dependencies."""

    issuer: str
    client_id: str
    public_base_url: str
    state_signing_key: str = Field(repr=False)
    cookie_prefix: str = "app"
    access_cookie_name: str | None = None
    refresh_cookie_name: str | None = None
    state_cookie_name: str | None = None
    csrf_cookie_name: str = DEFAULT_CSRF_COOKIE_NAME
    csrf_header_name: str = DEFAULT_CSRF_HEADER_NAME
    auth_prefix: str = "/api/v1/auth"
    api_cookie_path: str = "/api"
    refresh_cookie_path: str | None = None
    legacy_refresh_cookie_paths: tuple[str, ...] = ()
    scopes: str = "openid profile email offline_access"
    idp_hint: str | None = None
    cookie_secure: bool = True
    state_ttl_seconds: int = DEFAULT_STATE_TTL_SECONDS
    owner_emails: frozenset[str] | None = None
    site_cookie_name: str | None = None
    site_cookie_ttl_seconds: int = DEFAULT_SITE_TTL_SECONDS

    @model_validator(mode="after")
    def _validate(self) -> BFFConfig:
        for name in ("issuer", "client_id", "public_base_url", "state_signing_key"):
            if not getattr(self, name).strip():
                raise ValueError(f"{name} must not be empty")
        if not _PREFIX_RE.match(self.cookie_prefix):
            raise ValueError("cookie_prefix must match [A-Za-z0-9_-]+")
        if not self.auth_prefix.startswith("/"):
            raise ValueError("auth_prefix must start with '/'")
        if self.site_cookie_name is not None and not _PREFIX_RE.match(self.site_cookie_name):
            raise ValueError("site_cookie_name must match [A-Za-z0-9_-]+")
        return self

    @property
    def resolved_access_cookie_name(self) -> str:
        return self.access_cookie_name or f"{self.cookie_prefix}_access_token"

    @property
    def resolved_refresh_cookie_name(self) -> str:
        return self.refresh_cookie_name or f"{self.cookie_prefix}_refresh_token"

    @property
    def resolved_state_cookie_name(self) -> str:
        return self.state_cookie_name or f"{self.cookie_prefix}_oidc_state"

    @property
    def resolved_refresh_cookie_path(self) -> str:
        return self.refresh_cookie_path or self.auth_prefix

    @property
    def callback_uri(self) -> str:
        return f"{self.public_base_url.rstrip('/')}{self.auth_prefix}/callback"


def set_bff_session_cookies(
    response: Response,
    config: BFFConfig,
    *,
    access_token: str,
    refresh_token: str | None,
    site_token: str | None = None,
) -> None:
    """Set HttpOnly access/refresh cookies, optional edge site cookie, and CSRF cookie."""
    secure = config.cookie_secure
    response.set_cookie(
        config.resolved_access_cookie_name,
        access_token,
        httponly=True,
        secure=secure,
        samesite="lax",
        path=config.api_cookie_path,
    )
    if refresh_token:
        response.set_cookie(
            config.resolved_refresh_cookie_name,
            refresh_token,
            httponly=True,
            secure=secure,
            samesite="lax",
            path=config.resolved_refresh_cookie_path,
        )
    if config.site_cookie_name and site_token:
        response.set_cookie(
            config.site_cookie_name,
            site_token,
            max_age=config.site_cookie_ttl_seconds,
            httponly=True,
            secure=secure,
            samesite="lax",
            path="/",
        )
    response.set_cookie(
        config.csrf_cookie_name,
        secrets.token_urlsafe(24),
        httponly=False,
        secure=secure,
        samesite="lax",
        path="/",
    )


def clear_bff_session_cookies(response: Response, config: BFFConfig) -> None:
    """Delete all BFF access, refresh (including legacy paths), site, and CSRF cookies."""
    secure = config.cookie_secure
    response.delete_cookie(config.resolved_access_cookie_name, path=config.api_cookie_path, secure=secure)
    response.delete_cookie(
        config.resolved_refresh_cookie_name,
        path=config.resolved_refresh_cookie_path,
        secure=secure,
    )
    for legacy_path in config.legacy_refresh_cookie_paths:
        response.delete_cookie(config.resolved_refresh_cookie_name, path=legacy_path, secure=secure)
    if config.site_cookie_name:
        response.delete_cookie(config.site_cookie_name, path="/", secure=secure)
    response.delete_cookie(config.csrf_cookie_name, path="/", secure=secure)


def problem_response(status_code: int, title: str, detail: str, instance: str) -> JSONResponse:
    return JSONResponse(
        {
            "type": f"https://httpstatuses.com/{status_code}",
            "title": title,
            "status": status_code,
            "detail": detail,
            "instance": instance,
        },
        status_code=status_code,
        media_type=_PROBLEM_JSON,
    )


def check_principal_policy(
    principal: Principal,
    config: BFFConfig,
    principal_policy: PrincipalPolicy | None,
) -> str | None:
    if config.owner_emails is not None and not is_owner_email(principal.email, config.owner_emails):
        return "This service is private to its owner."
    if principal_policy is not None and not principal_policy(principal):
        return "Principal denied by service policy."
    return None


def create_bff_principal_dependency(
    config: BFFConfig,
    verifier: JWTVerifier,
    *,
    principal_policy: PrincipalPolicy | None = None,
    openapi_scheme_name: str = "cookieSession",
) -> PrincipalDep:
    """Return a FastAPI dependency verifying Bearer/cookie JWTs, CSRF, and owner/custom policy."""
    cookie_scheme = APIKeyCookie(
        name=config.resolved_access_cookie_name,
        scheme_name=openapi_scheme_name,
        auto_error=False,
    )
    base_dep = create_principal_dependency(
        verifier,
        cookie_name=config.resolved_access_cookie_name,
        csrf_cookie_name=config.csrf_cookie_name,
        csrf_header_name=config.csrf_header_name,
    )

    async def _current_principal(
        request: Request,
        _cookie_doc: str | None = Security(cookie_scheme),
    ) -> Principal:
        principal = await base_dep(request)
        denial = check_principal_policy(principal, config, principal_policy)
        if denial is not None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=denial)
        return principal

    return _current_principal
