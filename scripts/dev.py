"""Local Developer Sandbox CLI (scripts/dev.py) for identity-service."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SRC_DIR = _REPO_ROOT / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from devkit.database import DEFAULT_DEV_PG_PORT, DevEnvironmentError  # noqa: E402
from devkit.sandbox import (  # noqa: E402
    collect_doctor_report,
    prepare_sandbox,
    reset_sandbox,
    run_alembic_upgrade,
)


def _emit(payload: dict[str, Any], *, as_json: bool) -> None:
    if as_json:
        sys.stdout.write(json.dumps(payload, indent=2) + "\n")
        return
    for key, value in payload.items():
        sys.stdout.write(f"{key}: {value}\n")


def _cmd_up(args: argparse.Namespace) -> int:
    worktree = Path(args.worktree).resolve()
    state, env_vars = prepare_sandbox(
        worktree,
        db_mode=args.db,
        port=args.port,
        pg_port=args.pg_port,
        explicit_database_url=args.database_url or "",
        provision_db=not args.skip_db_provision,
    )
    if not args.skip_migrations:
        run_alembic_upgrade(worktree, env_vars=env_vars)

    summary = {
        "status": "ready",
        "app_env": state.app_env,
        "issuer": state.issuer,
        "port": state.port,
        "db_mode": state.db_mode,
        "database": state.database_name,
        "active_kid": state.active_kid,
        "keyring_file": state.keyring_file,
        "admin_key_file": state.admin_key_file,
    }
    _emit(summary, as_json=args.json)
    if args.check_only:
        return 0

    os.environ.update(env_vars)
    import uvicorn

    uvicorn.run(
        "composition.app:app",
        app_dir=str(worktree / "src"),
        host="127.0.0.1",
        port=state.port,
        reload=not args.no_reload,
    )
    return 0


def _cmd_doctor(args: argparse.Namespace) -> int:
    report = collect_doctor_report(
        Path(args.worktree).resolve(),
        db_mode=args.db,
        pg_port=args.pg_port,
    )
    _emit(report, as_json=args.json)
    return 0 if report["ok"] else 1


def _cmd_reset(args: argparse.Namespace) -> int:
    result = reset_sandbox(
        Path(args.worktree).resolve(),
        db_mode=args.db,
        pg_port=args.pg_port,
        rotate_keys=args.all,
    )
    _emit(result, as_json=args.json)
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser for scripts/dev.py."""
    parser = argparse.ArgumentParser(description="Local developer sandbox CLI.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_up = sub.add_parser("up", help="Prepare local Postgres/keys, migrate, and run uvicorn.")
    p_up.add_argument("--worktree", default=str(_REPO_ROOT))
    p_up.add_argument("--db", choices=["postgres", "sqlite"], default="postgres")
    p_up.add_argument("--port", type=int, default=None)
    p_up.add_argument("--pg-port", type=int, default=DEFAULT_DEV_PG_PORT)
    p_up.add_argument("--database-url", default="")
    p_up.add_argument("--no-reload", action="store_true")
    p_up.add_argument("--no-seed", action="store_true")
    p_up.add_argument("--skip-db-provision", action="store_true")
    p_up.add_argument("--skip-migrations", action="store_true")
    p_up.add_argument("--check-only", action="store_true")
    p_up.add_argument("--json", action="store_true")

    p_doc = sub.add_parser("doctor", help="Inspect sandbox readiness and local state.")
    p_doc.add_argument("--worktree", default=str(_REPO_ROOT))
    p_doc.add_argument("--db", choices=["postgres", "sqlite"], default="postgres")
    p_doc.add_argument("--pg-port", type=int, default=DEFAULT_DEV_PG_PORT)
    p_doc.add_argument("--json", action="store_true")

    p_rst = sub.add_parser("reset", help="Reset worktree sandbox database and mailbox.")
    p_rst.add_argument("--worktree", default=str(_REPO_ROOT))
    p_rst.add_argument("--db", choices=["postgres", "sqlite"], default="postgres")
    p_rst.add_argument("--pg-port", type=int, default=DEFAULT_DEV_PG_PORT)
    p_rst.add_argument("--all", action="store_true")
    p_rst.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for local developer sandbox commands."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "up":
            return _cmd_up(args)
        if args.command == "doctor":
            return _cmd_doctor(args)
        if args.command == "reset":
            return _cmd_reset(args)
    except DevEnvironmentError as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2
    except Exception as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
