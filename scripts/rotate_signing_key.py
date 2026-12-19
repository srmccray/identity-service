"""Zero-downtime overlapping Ed25519 signing key rotation and pruning CLI."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Protocol

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)


class SsmClient(Protocol):
    """Minimal SSM get/put protocol for dependency injection."""

    def get_parameter(self, *, Name: str, WithDecryption: bool) -> dict[str, Any]: ...

    def put_parameter(
        self,
        *,
        Name: str,
        Value: str,
        Type: str,
        Overwrite: bool,
    ) -> Any: ...


def _parse_keyring_dict(raw_json: str) -> tuple[str, dict[str, str]]:
    parsed = json.loads(raw_json)
    if not isinstance(parsed, dict):
        raise ValueError("Keyring JSON must be an object with 'active_kid' and 'keys'.")
    active_kid = str(parsed.get("active_kid") or "").strip()
    raw_keys = parsed.get("keys")
    if not active_kid or not isinstance(raw_keys, dict) or not raw_keys:
        raise ValueError("Keyring JSON must define non-empty 'active_kid' and 'keys'.")
    keys = {str(k).strip(): str(v) for k, v in raw_keys.items() if str(k).strip()}
    if active_kid not in keys:
        raise ValueError(f"active_kid '{active_kid}' is missing from keys.")
    return active_kid, keys


def _generate_ed25519_pem() -> str:
    private_key = Ed25519PrivateKey.generate()
    return private_key.private_bytes(
        encoding=Encoding.PEM,
        format=PrivateFormat.PKCS8,
        encryption_algorithm=NoEncryption(),
    ).decode("utf-8")


def rotate_keyring_payload(raw_json: str, *, new_kid: str) -> str:
    """Activate a fresh Ed25519 key while retaining all previous keys for overlapping verification."""
    clean_kid = new_kid.strip()
    if not clean_kid:
        raise ValueError("new_kid must not be empty.")
    _active_kid, keys = _parse_keyring_dict(raw_json)
    if clean_kid in keys:
        raise ValueError(f"Key ID '{clean_kid}' already exists in keyring.")
    updated_keys = dict(keys)
    updated_keys[clean_kid] = _generate_ed25519_pem()
    return json.dumps({"active_kid": clean_kid, "keys": updated_keys})


def prune_keyring_payload(raw_json: str, *, prune_kid: str) -> str:
    """Safely remove a retired key, refusing to prune active_kid or leave zero keys."""
    clean_kid = prune_kid.strip()
    if not clean_kid:
        raise ValueError("prune_kid must not be empty.")
    active_kid, keys = _parse_keyring_dict(raw_json)
    if clean_kid not in keys:
        raise ValueError(f"Key ID '{clean_kid}' does not exist in keyring.")
    if clean_kid == active_kid:
        raise ValueError(f"Cannot prune active_kid '{active_kid}'.")
    if len(keys) <= 1:
        raise ValueError("Cannot prune the last remaining signing key.")
    updated_keys = {k: v for k, v in keys.items() if k != clean_kid}
    return json.dumps({"active_kid": active_kid, "keys": updated_keys})


def format_redacted_keyring_summary(raw_json: str) -> dict[str, Any]:
    """Return active_kid and retiring_kids without exposing any private key material."""
    active_kid, keys = _parse_keyring_dict(raw_json)
    retiring = sorted(k for k in keys if k != active_kid)
    return {
        "active_kid": active_kid,
        "retiring_kids": retiring,
        "total_keys": len(keys),
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Rotate or prune Ed25519 signing keys with overlapping JWKS safety."
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--file", dest="file_path", type=Path)
    target.add_argument("--ssm-param", default="")

    op = parser.add_mutually_exclusive_group(required=True)
    op.add_argument("--new-kid", default="")
    op.add_argument("--prune-kid", default="")

    parser.add_argument("--region", default="us-east-1")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, *, ssm_client: SsmClient | None = None) -> int:
    """CLI entrypoint for rotating or pruning Ed25519 signing keys."""
    args = _parse_args(argv)
    if args.file_path is not None:
        raw_json = args.file_path.read_text(encoding="utf-8")
    else:
        if ssm_client is None:
            import boto3

            ssm_client = boto3.client("ssm", region_name=args.region)
        resp = ssm_client.get_parameter(Name=args.ssm_param, WithDecryption=True)
        raw_json = str(resp["Parameter"]["Value"])

    before = format_redacted_keyring_summary(raw_json)
    try:
        if args.new_kid:
            updated_json = rotate_keyring_payload(raw_json, new_kid=args.new_kid)
            operation = "rotate"
        else:
            updated_json = prune_keyring_payload(raw_json, prune_kid=args.prune_kid)
            operation = "prune"
    except ValueError as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 1

    after = format_redacted_keyring_summary(updated_json)
    applied = False
    if args.apply:
        if args.file_path is not None:
            args.file_path.write_text(updated_json, encoding="utf-8")
        else:
            assert ssm_client is not None
            ssm_client.put_parameter(
                Name=args.ssm_param,
                Value=updated_json,
                Type="SecureString",
                Overwrite=True,
            )
        applied = True

    sys.stdout.write(
        json.dumps(
            {
                "operation": operation,
                "applied": applied,
                "before": before,
                "after": after,
            },
            indent=2,
        )
        + "\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
