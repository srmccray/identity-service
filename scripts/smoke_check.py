"""Deep post-deploy HTTP smoke checks for auth.stephenmccray.com (TASK-0024)."""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass

import httpx


@dataclass(frozen=True)
class SmokeResult:
    """Outcome of checking a single post-deploy endpoint."""

    path: str
    ok: bool
    status_code: int
    detail: str


def validate_healthz(
    status_code: int,
    body: str,
    *,
    require_db: bool = False,
) -> tuple[bool, str]:
    """Validate GET /healthz response contract (and db=='ok' when require_db=True)."""
    if status_code != 200:
        return False, f"expected HTTP 200, got {status_code}"
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return False, "response body is not valid JSON"
    if not isinstance(data, dict) or data.get("status") != "ok":
        return False, f"unexpected healthz payload: {data!r}"
    if require_db and data.get("db") != "ok":
        return False, f"database readiness failed: {data.get('db')!r}"
    return True, "ok (db=ok)" if require_db else "ok"


def validate_jwks(status_code: int, body: str) -> tuple[bool, str]:
    """Validate GET /.well-known/jwks.json response contract."""
    if status_code != 200:
        return False, f"expected HTTP 200, got {status_code}"
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return False, "response body is not valid JSON"
    keys = data.get("keys") if isinstance(data, dict) else None
    if not isinstance(keys, list) or len(keys) == 0:
        return False, "JWKS payload must contain a non-empty 'keys' list"
    return True, f"{len(keys)} key(s)"


def validate_oidc_discovery(
    status_code: int,
    body: str,
    expected_issuer: str,
) -> tuple[bool, str]:
    """Validate GET /.well-known/openid-configuration response contract."""
    if status_code != 200:
        return False, f"expected HTTP 200, got {status_code}"
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return False, "response body is not valid JSON"
    if not isinstance(data, dict):
        return False, "OIDC discovery payload must be a JSON object"
    expected = expected_issuer.rstrip("/")
    actual = str(data.get("issuer", "")).rstrip("/")
    if actual != expected:
        return False, f"issuer mismatch: expected {expected!r}, got {actual!r}"
    for key in ("jwks_uri", "authorization_endpoint", "token_endpoint"):
        if not data.get(key):
            return False, f"missing required discovery field {key!r}"
    return True, "ok"


def validate_portal_html(status_code: int, body: str) -> tuple[bool, str]:
    """Validate Hosted Portal root HTML shell response."""
    if status_code != 200:
        return False, f"expected HTTP 200, got {status_code}"
    lowered = body.lower()
    if "<!doctype html" not in lowered and "<html" not in lowered:
        return False, "portal root response does not appear to be HTML"
    return True, "ok"


def _check_with_retries(
    client: httpx.Client,
    url: str,
    path: str,
    validator: Callable[[int, str], tuple[bool, str]],
    *,
    retries: int,
    retry_delay: float,
) -> SmokeResult:
    last_status = 0
    last_detail = "request not attempted"
    attempts = max(1, retries)
    for attempt in range(attempts):
        try:
            resp = client.get(url)
            last_status = resp.status_code
            ok, last_detail = validator(resp.status_code, resp.text)
            if ok:
                return SmokeResult(path=path, ok=True, status_code=last_status, detail=last_detail)
        except httpx.HTTPError as exc:
            last_status = 0
            last_detail = f"HTTP error: {exc}"
        if attempt < attempts - 1 and retry_delay > 0:
            time.sleep(retry_delay)
    return SmokeResult(path=path, ok=False, status_code=last_status, detail=last_detail)


def run_smoke_checks(
    base_url: str,
    *,
    retries: int = 3,
    retry_delay: float = 2.0,
    timeout: float = 20.0,
    check_db: bool = True,
    client: httpx.Client | None = None,
) -> list[SmokeResult]:
    """Run all post-deploy smoke checks against base_url."""
    normalized_base = base_url.rstrip("/")
    health_path = "/healthz?check_db=true" if check_db else "/healthz"
    checks: list[tuple[str, Callable[[int, str], tuple[bool, str]]]] = [
        (health_path, lambda code, body: validate_healthz(code, body, require_db=check_db)),
        ("/.well-known/jwks.json", validate_jwks),
        (
            "/.well-known/openid-configuration",
            lambda code, body: validate_oidc_discovery(code, body, normalized_base),
        ),
        ("/", validate_portal_html),
    ]

    owns_client = client is None
    active_client = client if client is not None else httpx.Client(timeout=timeout, follow_redirects=True)
    try:
        return [
            _check_with_retries(
                active_client,
                f"{normalized_base}{path}",
                path,
                validator,
                retries=retries,
                retry_delay=retry_delay,
            )
            for path, validator in checks
        ]
    finally:
        if owns_client:
            active_client.close()


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for post-deploy multi-endpoint smoke verification."""
    parser = argparse.ArgumentParser(description="Run deep post-deploy smoke checks.")
    parser.add_argument("--base-url", default="https://auth.stephenmccray.com")
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--retry-delay", type=float, default=2.0)
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--no-check-db", action="store_true")
    parser.add_argument("--json", dest="as_json", action="store_true")
    args = parser.parse_args(argv)

    results = run_smoke_checks(
        args.base_url,
        retries=args.retries,
        retry_delay=args.retry_delay,
        timeout=args.timeout,
        check_db=not args.no_check_db,
    )
    all_ok = all(r.ok for r in results)

    if args.as_json:
        sys.stdout.write(json.dumps([asdict(r) for r in results], indent=2) + "\n")
    else:
        for res in results:
            tag = "OK" if res.ok else "FAIL"
            stream = sys.stdout if res.ok else sys.stderr
            stream.write(f"{tag}: {res.path} (HTTP {res.status_code}) - {res.detail}\n")

    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
