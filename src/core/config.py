"""Typed configuration with env-first precedence and AWS SSM Parameter Store overlay."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from contextvars import ContextVar
from typing import Any, Literal
from urllib.parse import urlsplit, urlunsplit

from pydantic import Field, field_validator
from pydantic.fields import FieldInfo
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

AppEnv = Literal["local", "test", "staging", "production"]

SsmLoader = Callable[[str], dict[str, str]]

_ssm_loader_var: ContextVar[SsmLoader | None] = ContextVar("ssm_loader", default=None)
_SECRET_FIELDS = frozenset(
    {
        "admin_api_key",
        "ed25519_signing_keys_json",
        "google_client_secret",
    }
)
_URL_CREDENTIALS_RE = re.compile(r"^([^:@]+):([^@]*)@(.+)$")


def default_ssm_loader(prefix: str) -> dict[str, str]:
    """Load decrypted parameters recursively from AWS SSM Parameter Store."""
    import boto3

    client = boto3.client("ssm")
    params: dict[str, str] = {}
    next_token: str | None = None
    normalized_prefix = prefix.rstrip("/") + "/"

    while True:
        kwargs: dict[str, Any] = {
            "Path": prefix,
            "Recursive": True,
            "WithDecryption": True,
        }
        if next_token:
            kwargs["NextToken"] = next_token

        response = client.get_parameters_by_path(**kwargs)
        for item in response.get("Parameters", []):
            name = str(item.get("Name", ""))
            value = str(item.get("Value", ""))
            key = name.removeprefix(normalized_prefix).lstrip("/").lower()
            params[key] = value

        next_token = response.get("NextToken")
        if not next_token:
            break

    return params


def _normalize_ssm_keys(prefix: str, raw_params: dict[str, str]) -> dict[str, str]:
    normalized_prefix = prefix.rstrip("/") + "/"
    normalized: dict[str, str] = {}
    for raw_key, raw_value in raw_params.items():
        key = raw_key
        if key.startswith(normalized_prefix):
            key = key.removeprefix(normalized_prefix)
        elif "/" in key:
            key = key.rsplit("/", 1)[-1]
        normalized[key.strip("/").lower()] = raw_value
    return normalized


def _redact_database_url(database_url: str) -> str:
    """Mask any embedded password in a database connection URL."""
    parts = urlsplit(database_url)
    if not parts.netloc or "@" not in parts.netloc:
        return database_url
    match = _URL_CREDENTIALS_RE.match(parts.netloc)
    if not match:
        return database_url
    username, _password, host_part = match.groups()
    redacted_netloc = f"{username}:***@{host_part}"
    return urlunsplit((parts.scheme, redacted_netloc, parts.path, parts.query, parts.fragment))


class _SsmSettingsSource(PydanticBaseSettingsSource):
    """Pydantic settings source resolving values from AWS SSM Parameter Store."""

    def get_field_value(self, field: FieldInfo, field_name: str) -> tuple[Any, str, bool]:
        return None, field_name, False

    def __call__(self) -> dict[str, Any]:
        prefix = str(self.current_state.get("ssm_parameter_prefix", "") or "").strip()
        if not prefix:
            return {}

        loader = _ssm_loader_var.get() or default_ssm_loader
        raw_params = loader(prefix)
        normalized = _normalize_ssm_keys(prefix, raw_params)

        resolved: dict[str, Any] = {}
        for field_name, field_info in self.settings_cls.model_fields.items():
            lookup_key = field_name.lower()
            if lookup_key not in normalized:
                continue
            raw_value = normalized[lookup_key]
            try:
                resolved[field_name] = self.prepare_field_value(
                    field_name, field_info, raw_value, False
                )
            except json.JSONDecodeError:
                resolved[field_name] = raw_value
        return resolved


class Settings(BaseSettings):
    """Application runtime settings with env-first precedence over SSM."""

    model_config = SettingsConfigDict(
        env_file=(".env", ".env.local"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    ssm_parameter_prefix: str = ""
    app_env: AppEnv = "local"
    database_url: str = "sqlite+aiosqlite:///./.local_dev.db"
    database_url_unpooled: str = ""
    issuer: str = "https://auth.stephenmccray.com"
    cookie_secure: bool = False
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "https://movies.stephenmccray.com",
        ]
    )
    admin_api_key: str = ""
    ed25519_signing_keys_json: str = ""
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/v1/auth/google/callback"
    google_auth_url: str = "https://accounts.google.com/o/oauth2/v2/auth"
    google_token_url: str = "https://oauth2.googleapis.com/token"
    google_tokeninfo_url: str = "https://oauth2.googleapis.com/tokeninfo"
    dev_mailbox_dir: str = ""
    dev_webhook_dispatch_interval_seconds: float = 0.0
    ses_source_email: str = ""
    aws_region: str = "us-east-1"
    allow_password_auth: bool = True
    allowed_emails: list[str] = Field(default_factory=list)
    use_null_pool: bool = False
    debug: bool = False

    def __init__(self, ssm_loader: SsmLoader | None = None, **values: Any) -> None:
        token = _ssm_loader_var.set(ssm_loader)
        try:
            super().__init__(**values)
        finally:
            _ssm_loader_var.reset(token)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: Any) -> Any:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                return json.loads(stripped)
            return [origin.strip() for origin in stripped.split(",") if origin.strip()]
        return value

    @field_validator("allowed_emails", mode="before")
    @classmethod
    def _parse_allowed_emails(cls, value: Any) -> Any:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            items = json.loads(stripped) if stripped.startswith("[") else stripped.split(",")
            return [str(item).strip().lower() for item in items if str(item).strip()]
        if isinstance(value, list):
            return [str(item).strip().lower() for item in value if str(item).strip()]
        return value

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            _SsmSettingsSource(settings_cls),
            file_secret_settings,
        )

    def redacted_summary(self) -> dict[str, Any]:
        """Return a log-safe dictionary of settings with all secrets masked."""
        data = self.model_dump()
        data["database_url"] = _redact_database_url(self.database_url)
        if data.get("database_url_unpooled"):
            data["database_url_unpooled"] = _redact_database_url(self.database_url_unpooled)
        for secret_field in _SECRET_FIELDS:
            data[secret_field] = "[REDACTED]" if data.get(secret_field) else ""
        return data
