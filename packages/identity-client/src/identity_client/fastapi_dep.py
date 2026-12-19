"""FastAPI dependencies for stateless principal extraction, CSRF enforcement, and RBAC."""

from __future__ import annotations

import hmac
from collections.abc import Awaitable, Callable

from fastapi import Depends, HTTPException, Request, status

from identity_client.models import Principal, TokenVerificationError
from identity_client.verifier import JWTVerifier

_UNSAFE_HTTP_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_BEARER_CHALLENGE_HEADERS = {"WWW-Authenticate": "Bearer"}


def _extract_bearer_token(auth_header: str) -> str:
    scheme, _, credentials = auth_header.partition(" ")
    token = credentials.strip()
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Authorization header",
            headers=_BEARER_CHALLENGE_HEADERS,
        )
    return token


def _verify_csrf_double_submit(
    request: Request,
    csrf_cookie_name: str,
    csrf_header_name: str,
) -> None:
    if request.method.upper() not in _UNSAFE_HTTP_METHODS:
        return
    csrf_cookie = request.cookies.get(csrf_cookie_name)
    csrf_header = request.headers.get(csrf_header_name)
    if not csrf_cookie or not csrf_header or not hmac.compare_digest(csrf_cookie, csrf_header):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF token missing or invalid",
        )


def create_principal_dependency(
    verifier: JWTVerifier,
    cookie_name: str | None = None,
    csrf_cookie_name: str = "csrf_token",
    csrf_header_name: str = "X-CSRF-Token",
) -> Callable[[Request], Awaitable[Principal]]:
    """Build an async FastAPI dependency that verifies Bearer or cookie tokens into Principal."""

    async def _current_principal(request: Request) -> Principal:
        auth_header = request.headers.get("Authorization")
        if auth_header is not None:
            token = _extract_bearer_token(auth_header)
        elif cookie_name is not None:
            token = request.cookies.get(cookie_name) or ""
            if not token:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Missing authentication token",
                    headers=_BEARER_CHALLENGE_HEADERS,
                )
            _verify_csrf_double_submit(request, csrf_cookie_name, csrf_header_name)
        else:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing authentication token",
                headers=_BEARER_CHALLENGE_HEADERS,
            )

        try:
            principal = await verifier.verify_token(token)
        except TokenVerificationError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=str(exc),
                headers=_BEARER_CHALLENGE_HEADERS,
            ) from exc

        request.state.principal = principal
        return principal

    return _current_principal


def _get_principal_from_state(request: Request) -> Principal:
    principal = getattr(request.state, "principal", None)
    if not isinstance(principal, Principal):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers=_BEARER_CHALLENGE_HEADERS,
        )
    return principal


def _build_claim_guard(
    required_values: tuple[str, ...],
    claim_attr: str,
    claim_label: str,
    principal_dep: Callable[..., Awaitable[Principal]] | None = None,
) -> Callable[..., Awaitable[Principal]]:
    def _enforce(principal: Principal) -> Principal:
        granted = set(getattr(principal, claim_attr))
        missing = [item for item in required_values if item not in granted]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required {claim_label}: {', '.join(missing)}",
            )
        return principal

    if principal_dep is not None:

        async def _guard_with_dep(principal: Principal = Depends(principal_dep)) -> Principal:
            return _enforce(principal)

        return _guard_with_dep

    async def _guard_from_state(request: Request) -> Principal:
        return _enforce(_get_principal_from_state(request))

    return _guard_from_state


def require_scopes(
    *scopes: str,
    principal_dep: Callable[..., Awaitable[Principal]] | None = None,
) -> Callable[..., Awaitable[Principal]]:
    """Return a FastAPI dependency enforcing that Principal contains all required scopes."""
    return _build_claim_guard(scopes, "scopes", "scopes", principal_dep=principal_dep)


def require_roles(
    *roles: str,
    principal_dep: Callable[..., Awaitable[Principal]] | None = None,
) -> Callable[..., Awaitable[Principal]]:
    """Return a FastAPI dependency enforcing that Principal contains all required roles."""
    return _build_claim_guard(roles, "roles", "roles", principal_dep=principal_dep)


def _permission_satisfied(granted: str, required: str) -> bool:
    if granted == "*:*" or granted == required:
        return True
    if ":" not in granted or ":" not in required:
        return False
    g_res, g_act = granted.split(":", 1)
    r_res, r_act = required.split(":", 1)
    return (g_res == r_res and g_act == "*") or (g_res == "*" and g_act == r_act)


def require_permission(
    *permissions: str,
    principal_dep: Callable[..., Awaitable[Principal]] | None = None,
) -> Callable[..., Awaitable[Principal]]:
    """Return a FastAPI dependency enforcing offline RBAC permissions (supports wildcards)."""
    required = tuple(perm.strip().lower() for perm in permissions if perm.strip())

    def _enforce(principal: Principal) -> Principal:
        granted = [p.strip().lower() for p in principal.perms if p.strip()]
        missing = [
            req for req in required if not any(_permission_satisfied(g, req) for g in granted)
        ]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required permissions: {', '.join(missing)}",
            )
        return principal

    if principal_dep is not None:

        async def _guard_with_dep(principal: Principal = Depends(principal_dep)) -> Principal:
            return _enforce(principal)

        return _guard_with_dep

    async def _guard_from_state(request: Request) -> Principal:
        return _enforce(_get_principal_from_state(request))

    return _guard_from_state
