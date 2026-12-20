"""Deterministic offline OpenAPI schema exporter."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI

from composition.app import create_app
from core.config import Settings


def build_offline_app() -> FastAPI:
    """Create a FastAPI instance configured for zero-DB offline schema export."""
    offline_settings = Settings(
        _env_file=None,
        app_env="production",
        database_url="sqlite+aiosqlite:///:memory:",
        ssm_parameter_prefix="",
    )
    return create_app(offline_settings)


def export_openapi_schema(application: FastAPI | None = None) -> dict[str, Any]:
    """Return the OpenAPI schema dictionary without requiring a live database."""
    target_app = application if application is not None else build_offline_app()
    return target_app.openapi()


def render_openapi_json(application: FastAPI | None = None) -> str:
    """Render deterministic, sorted, formatted OpenAPI JSON."""
    schema = export_openapi_schema(application)
    return json.dumps(schema, sort_keys=True, indent=2) + "\n"


def write_openapi_json(
    output_path: str | Path,
    application: FastAPI | None = None,
) -> Path:
    """Write deterministic OpenAPI JSON to the given file path."""
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_openapi_json(application), encoding="utf-8")
    return target


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for offline OpenAPI JSON export."""
    parser = argparse.ArgumentParser(
        description="Export deterministic OpenAPI schema JSON without a live database."
    )
    parser.add_argument(
        "-o",
        "--output",
        default=None,
        help="Destination file path (defaults to stdout; use '-' for stdout).",
    )
    args = parser.parse_args(argv)

    if args.output and args.output != "-":
        write_openapi_json(args.output)
    else:
        sys.stdout.write(render_openapi_json())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
