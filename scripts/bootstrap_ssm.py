"""Generate and safely apply /identity-service/prod SSM SecureString parameters."""

from __future__ import annotations

import argparse
import json
import secrets
import sys
from dataclasses import dataclass
from typing import Any, Protocol

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)


class SsmWriter(Protocol):
    """Minimal SSM PutParameter client interface for dependency injection."""

    def put_parameter(
        self,
        *,
        Name: str,
        Value: str,
        Type: str,
        Overwrite: bool,
    ) -> Any:
        """Persist a single parameter into AWS SSM Parameter Store."""
        ...


@dataclass(frozen=True)
class BootstrapConfig:
    """Configuration options for generating SSM parameters."""

    prefix: str = "/identity-service/prod"
    issuer: str = "https://auth.stephenmccray.com"
    database_url: str = ""
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = ""
    ses_source_email: str = ""
    aws_region: str = "us-east-1"
    kid: str = "kid-prod-1"


def generate_ed25519_signing_keys_json(kid: str = "kid-prod-1") -> str:
    """Generate a fresh Ed25519 PKCS8 private key payload compatible with Ed25519Keyring."""
    private_key = Ed25519PrivateKey.generate()
    pem_bytes = private_key.private_bytes(
        encoding=Encoding.PEM,
        format=PrivateFormat.PKCS8,
        encryption_algorithm=NoEncryption(),
    )
    payload = {
        "active_kid": kid,
        "keys": {
            kid: pem_bytes.decode("utf-8"),
        },
    }
    return json.dumps(payload)


def build_ssm_parameters(cfg: BootstrapConfig) -> dict[str, str]:
    """Build the ordered map of full SSM parameter names to values."""
    clean_prefix = "/" + cfg.prefix.strip("/")
    clean_issuer = cfg.issuer.strip().rstrip("/")
    redirect_uri = (
        cfg.google_redirect_uri.strip()
        if cfg.google_redirect_uri.strip()
        else f"{clean_issuer}/v1/auth/google/callback"
    )
    admin_api_key = secrets.token_urlsafe(32)
    signing_keys_json = generate_ed25519_signing_keys_json(cfg.kid)

    params: dict[str, str] = {
        f"{clean_prefix}/ADMIN_API_KEY": admin_api_key,
        f"{clean_prefix}/ED25519_SIGNING_KEYS_JSON": signing_keys_json,
        f"{clean_prefix}/GOOGLE_REDIRECT_URI": redirect_uri,
        f"{clean_prefix}/AWS_REGION": cfg.aws_region.strip() or "us-east-1",
    }
    if cfg.database_url.strip():
        params[f"{clean_prefix}/DATABASE_URL"] = cfg.database_url.strip()
    if cfg.google_client_id.strip():
        params[f"{clean_prefix}/GOOGLE_CLIENT_ID"] = cfg.google_client_id.strip()
    if cfg.google_client_secret.strip():
        params[f"{clean_prefix}/GOOGLE_CLIENT_SECRET"] = cfg.google_client_secret.strip()
    if cfg.ses_source_email.strip():
        params[f"{clean_prefix}/SES_SOURCE_EMAIL"] = cfg.ses_source_email.strip()
    return params


_SENSITIVE_SUFFIXES = (
    "DATABASE_URL",
    "ADMIN_API_KEY",
    "ED25519_SIGNING_KEYS_JSON",
    "GOOGLE_CLIENT_SECRET",
)


def format_redacted_preview(params: dict[str, str]) -> dict[str, str]:
    """Redact secret values while keeping non-secret config readable for dry-run review."""
    preview: dict[str, str] = {}
    for name, value in params.items():
        if name.endswith(_SENSITIVE_SUFFIXES):
            preview[name] = f"[REDACTED len={len(value)}]"
        else:
            preview[name] = value
    return preview


def apply_ssm_parameters(
    params: dict[str, str],
    *,
    apply: bool = False,
    ssm_client: SsmWriter | None = None,
    region_name: str = "us-east-1",
) -> dict[str, Any]:
    """Preview (--dry-run) or push SecureString parameters to AWS SSM Parameter Store."""
    preview = format_redacted_preview(params)
    if not apply:
        return {"applied": False, "parameters": preview}

    if ssm_client is None:
        import boto3

        ssm_client = boto3.client("ssm", region_name=region_name)

    for name, value in params.items():
        ssm_client.put_parameter(
            Name=name,
            Value=value,
            Type="SecureString",
            Overwrite=True,
        )
    return {"applied": True, "count": len(params), "parameters": preview}


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Bootstrap /identity-service/prod SSM SecureString parameters."
    )
    parser.add_argument("--prefix", default="/identity-service/prod")
    parser.add_argument("--issuer", default="https://auth.stephenmccray.com")
    parser.add_argument("--database-url", default="")
    parser.add_argument("--google-client-id", default="")
    parser.add_argument("--google-client-secret", default="")
    parser.add_argument("--google-redirect-uri", default="")
    parser.add_argument("--ses-source-email", default="")
    parser.add_argument("--aws-region", default="us-east-1")
    parser.add_argument("--kid", default="kid-prod-1")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Preview redacted parameters.")
    mode.add_argument("--apply", action="store_true", help="Write parameters to AWS SSM.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, *, ssm_client: SsmWriter | None = None) -> int:
    """CLI entrypoint for previewing or applying SSM bootstrap parameters."""
    args = _parse_args(argv)
    cfg = BootstrapConfig(
        prefix=args.prefix,
        issuer=args.issuer,
        database_url=args.database_url,
        google_client_id=args.google_client_id,
        google_client_secret=args.google_client_secret,
        google_redirect_uri=args.google_redirect_uri,
        ses_source_email=args.ses_source_email,
        aws_region=args.aws_region,
        kid=args.kid,
    )
    params = build_ssm_parameters(cfg)
    result = apply_ssm_parameters(
        params,
        apply=bool(args.apply),
        ssm_client=ssm_client,
        region_name=cfg.aws_region,
    )
    sys.stdout.write(json.dumps(result, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
