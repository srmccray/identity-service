"""Installable FastAPI/Python verifier & Cookie BFF SDK for downstream apps."""

from identity_client.bff import (
    BFFConfig,
    BFFUserResponse,
    build_bff_router,
    clear_bff_session_cookies,
    create_bff_principal_dependency,
    set_bff_session_cookies,
)
from identity_client.bff_session import (
    csrf_matches,
    decode_signed_state,
    encode_signed_state,
    generate_pkce_pair,
    is_owner_email,
    parse_owner_emails,
    sanitize_return_to,
)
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
from identity_client.site_gate import (
    DEFAULT_SITE_COOKIE_NAME,
    DEFAULT_SITE_TTL_SECONDS,
    SITE_KEYS_PARAMETER_NAME,
    KeyRingSource,
    ReloadingKeyRing,
    SiteKeyRing,
    mint_site_token,
    verify_site_token,
)
from identity_client.site_key_ops import build_site_key_ring_source
from identity_client.verifier import JWTVerifier
from identity_client.webhooks import sign_webhook_payload, verify_webhook_signature

__all__ = [
    "__version__",
    "BFFConfig",
    "BFFUserResponse",
    "DEFAULT_SITE_COOKIE_NAME",
    "DEFAULT_SITE_TTL_SECONDS",
    "IdentityClientConfig",
    "JWKSClient",
    "JWTVerifier",
    "KeyRingSource",
    "LifecycleWebhookEvent",
    "Principal",
    "ReloadingKeyRing",
    "SITE_KEYS_PARAMETER_NAME",
    "SiteKeyRing",
    "TokenVerificationError",
    "WebhookVerificationError",
    "build_bff_router",
    "build_site_key_ring_source",
    "clear_bff_session_cookies",
    "create_bff_principal_dependency",
    "create_principal_dependency",
    "csrf_matches",
    "decode_signed_state",
    "encode_signed_state",
    "generate_pkce_pair",
    "is_owner_email",
    "mint_site_token",
    "parse_owner_emails",
    "require_permission",
    "require_roles",
    "require_scopes",
    "sanitize_return_to",
    "set_bff_session_cookies",
    "sign_webhook_payload",
    "verify_site_token",
    "verify_webhook_signature",
]

__version__ = "0.4.0"
