"""Public domain models and exceptions for the identity-client SDK."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator


class TokenVerificationError(Exception):
    """Raised when an access token fails header, signature, or claim verification."""


class WebhookVerificationError(Exception):
    """Raised when a lifecycle webhook fails signature, replay, or schema verification."""


class Principal(BaseModel):
    """Verified identity principal extracted statelessly from an EdDSA JWT."""

    sub: str
    email: str | None = None
    aud: str | list[str]
    iss: str
    roles: list[str] = Field(default_factory=list)
    scopes: list[str] = Field(default_factory=list)
    amr: list[str] = Field(default_factory=list)
    workspace_id: str | None = None
    ws_id: str | None = None
    ws_role: str | None = None
    perms: list[str] = Field(default_factory=list)
    jti: str | None = None
    exp: int

    @model_validator(mode="after")
    def _sync_workspace_id(self) -> Principal:
        if self.ws_id is None and self.workspace_id is not None:
            self.ws_id = self.workspace_id
        elif self.workspace_id is None and self.ws_id is not None:
            self.workspace_id = self.ws_id
        return self


class LifecycleWebhookEvent(BaseModel):
    """Typed lifecycle webhook event delivered by identity-service."""

    event_id: str
    event_type: str
    occurred_at: datetime
    data: dict[str, Any]


class IdentityClientConfig(BaseModel):
    """Configuration for offline JWKS fetching and JWT verification."""

    issuer: str
    audience: str
    jwks_url: str | None = None
    cache_ttl_seconds: int = 300
    refresh_cooldown_seconds: int = 5

    @model_validator(mode="after")
    def _populate_defaults(self) -> IdentityClientConfig:
        if not self.issuer.strip():
            raise ValueError("issuer must not be empty")
        if not self.audience.strip():
            raise ValueError("audience must not be empty")
        if self.cache_ttl_seconds < 0:
            raise ValueError("cache_ttl_seconds must be non-negative")
        if self.refresh_cooldown_seconds < 0:
            raise ValueError("refresh_cooldown_seconds must be non-negative")
        if self.jwks_url is None:
            self.jwks_url = f"{self.issuer.rstrip('/')}/.well-known/jwks.json"
        return self
