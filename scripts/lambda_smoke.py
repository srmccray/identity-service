"""In-container and local Lambda handler smoke verification plus archive size budget check."""

from __future__ import annotations

import argparse
import importlib
import json
import os
import sys
from pathlib import Path
from typing import Any

DEFAULT_MAX_ZIP_MB = 35.0
BYTES_PER_MB = 1024 * 1024


def _make_http_v2_event(method: str, path: str) -> dict[str, Any]:
    return {
        "version": "2.0",
        "routeKey": f"{method} {path}",
        "rawPath": path,
        "rawQueryString": "",
        "headers": {"host": "auth.stephenmccray.com"},
        "requestContext": {
            "http": {
                "method": method,
                "path": path,
                "protocol": "HTTP/1.1",
                "sourceIp": "127.0.0.1",
            }
        },
        "isBase64Encoded": False,
    }


def check_zip_budget(zip_path: Path, max_mb: float = DEFAULT_MAX_ZIP_MB) -> tuple[bool, float]:
    """Return (within_budget, size_mb) for the given Lambda zip archive."""
    if max_mb <= 0:
        raise ValueError("max_mb must be positive")
    size_mb = zip_path.stat().st_size / BYTES_PER_MB
    return size_mb <= max_mb, size_mb


def verify_lambda_handler() -> dict[str, int]:
    """Import lambda_handler and smoke-invoke offline endpoints via API Gateway v2 events."""
    task_root = os.environ.get("LAMBDA_TASK_ROOT", "").strip()
    if task_root and task_root not in sys.path:
        sys.path.insert(0, task_root)
    repo_root = Path(__file__).resolve().parent.parent
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))

    mod = importlib.import_module("lambda_handler")
    handler = mod.handler

    health_resp = handler(_make_http_v2_event("GET", "/healthz"), {})
    health_status = int(health_resp.get("statusCode", 0))
    if health_status != 200:
        raise RuntimeError(f"/healthz returned HTTP {health_status}: {health_resp}")
    health_body = json.loads(health_resp.get("body", "{}"))
    if health_body != {"status": "ok", "service": "identity-service"}:
        raise RuntimeError(f"Unexpected /healthz payload: {health_body}")

    oidc_resp = handler(_make_http_v2_event("GET", "/.well-known/openid-configuration"), {})
    oidc_status = int(oidc_resp.get("statusCode", 0))
    if oidc_status != 200:
        raise RuntimeError(
            f"/.well-known/openid-configuration returned HTTP {oidc_status}: {oidc_resp}"
        )
    oidc_body = json.loads(oidc_resp.get("body", "{}"))
    if "issuer" not in oidc_body:
        raise RuntimeError(f"Missing 'issuer' in OIDC discovery payload: {oidc_body}")

    return {"/healthz": health_status, "/.well-known/openid-configuration": oidc_status}


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for Lambda bundle size and handler smoke verification."""
    parser = argparse.ArgumentParser(description="Verify Lambda zip budget and handler smoke calls.")
    parser.add_argument("--zip", dest="zip_path", type=Path, default=None)
    parser.add_argument("--max-zip-mb", type=float, default=DEFAULT_MAX_ZIP_MB)
    parser.add_argument("--skip-handler", action="store_true")
    args = parser.parse_args(argv)

    if args.zip_path is not None:
        if not args.zip_path.is_file():
            sys.stderr.write(f"ERROR: Lambda archive not found: {args.zip_path}\n")
            return 1
        within, size_mb = check_zip_budget(args.zip_path, args.max_zip_mb)
        if not within:
            sys.stderr.write(
                f"ERROR: Lambda archive {args.zip_path} is {size_mb:.2f} MB "
                f"(exceeds {args.max_zip_mb:.2f} MB budget)\n"
            )
            return 1
        sys.stdout.write(
            f"OK: Lambda archive {args.zip_path} is {size_mb:.2f} MB "
            f"(budget: {args.max_zip_mb:.2f} MB)\n"
        )

    if not args.skip_handler:
        statuses = verify_lambda_handler()
        summary = ", ".join(f"{path}={code}" for path, code in statuses.items())
        sys.stdout.write(f"OK: lambda_handler smoke passed ({summary})\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
