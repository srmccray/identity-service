"""Installable FastAPI/Python verifier SDK for downstream apps (e.g., movie-ranking v2)."""

from identity_client.fastapi_dep import (
    create_principal_dependency,
    require_permission,
    require_roles,
    require_scopes,
)
from identity_client.jwks import JWKSClient
from identity_client.models import (
    IdentityClientConfig,
    LifecycleWebhookEvent,
    Principal,
    TokenVerificationError,
    WebhookVerificationError,
)
from identity_client.verifier import JWTVerifier
from identity_client.webhooks import sign_webhook_payload, verify_webhook_signature

__all__ = [
    "__version__",
    "IdentityClientConfig",
    "JWKSClient",
    "JWTVerifier",
    "LifecycleWebhookEvent",
    "Principal",
    "TokenVerificationError",
    "WebhookVerificationError",
    "create_principal_dependency",
    "require_permission",
    "require_roles",
    "require_scopes",
    "sign_webhook_payload",
    "verify_webhook_signature",
]

__version__ = "0.2.0"
