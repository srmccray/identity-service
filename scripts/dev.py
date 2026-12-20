"""Local Developer Sandbox CLI (scripts/dev.py) for identity-service."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import httpx

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SRC_DIR = _REPO_ROOT / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from devkit.cli_commands import (  # noqa: E402
    cmd_mail,
    cmd_seed,
    cmd_token,
    cmd_up,
    cmd_webhooks,
    emit_output,
)
from devkit.database import DEFAULT_DEV_PG_PORT, DevEnvironmentError  # noqa: E402
from devkit.sandbox import collect_doctor_report, reset_sandbox  # noqa: E402
from devkit.seeder import apply_dev_seed  # noqa: E402


async def _seed_in_process(
    worktree: Path, env_vars: dict[str, str], base_url: str
) -> dict[str, Any]:
    from composition.app import create_app
    from core.config import Settings

    kwargs: dict[str, Any] = {k.lower(): v for k, v in env_vars.items()}
    app = create_app(settings=Settings(_env_file=None, **kwargs), mount_portal=False)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url=base_url,
            timeout=15.0,
        ) as client:
            return await apply_dev_seed(
                client,
                repo_root=worktree,
                local_dir=worktree / ".local",
                admin_key=env_vars["ADMIN_API_KEY"],
                base_url=base_url,
            )
    finally:
        await app.state.engine.dispose()


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser for scripts/dev.py."""
    parser = argparse.ArgumentParser(description="Local developer sandbox CLI.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_up = sub.add_parser("up", help="Prepare local Postgres/keys, migrate, seed, and run.")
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

    p_seed = sub.add_parser("seed", help="Apply config/dev-seed.json against a running sandbox.")
    p_seed.add_argument("--worktree", default=str(_REPO_ROOT))
    p_seed.add_argument("--config", default="")
    p_seed.add_argument("--base-url", default="http://localhost:8000")
    p_seed.add_argument("--json", action="store_true")

    p_tok = sub.add_parser("token", help="Mint a local dev user, workspace, or M2M token.")
    p_tok.add_argument("--worktree", default=str(_REPO_ROOT))
    p_tok.add_argument("--user", default="owner")
    p_tok.add_argument("--workspace", default=None)
    p_tok.add_argument("--ws-role", default=None)
    p_tok.add_argument("--client", default="movie-ranking-web")
    p_tok.add_argument("--scope", default="")
    p_tok.add_argument("--perm", action="append", default=[])
    p_tok.add_argument("--ttl", type=int, default=900)
    p_tok.add_argument("--m2m", default="")
    p_tok.add_argument("--base-url", default="http://localhost:8000")
    p_tok.add_argument("--json", action="store_true")

    p_mail = sub.add_parser("mail", help="Inspect or clear the local dev mailbox.")
    p_mail.add_argument("--worktree", default=str(_REPO_ROOT))
    p_mail.add_argument("--latest", action="store_true")
    p_mail.add_argument("--clear", action="store_true")
    p_mail.add_argument("--json", action="store_true")

    p_wh = sub.add_parser("webhooks", help="Tail local webhook delivery and echo records.")
    p_wh.add_argument("action", choices=["tail"])
    p_wh.add_argument("--worktree", default=str(_REPO_ROOT))
    p_wh.add_argument("--limit", type=int, default=20)
    p_wh.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for local developer sandbox commands."""
    args = build_parser().parse_args(argv)
    try:
        if args.command == "up":
            return cmd_up(args, seed_runner=_seed_in_process)
        if args.command == "doctor":
            rep = collect_doctor_report(
                Path(args.worktree).resolve(), db_mode=args.db, pg_port=args.pg_port
            )
            emit_output(rep, as_json=args.json)
            return 0 if rep["ok"] else 1
        if args.command == "reset":
            res = reset_sandbox(
                Path(args.worktree).resolve(),
                db_mode=args.db,
                pg_port=args.pg_port,
                rotate_keys=args.all,
            )
            emit_output(res, as_json=args.json)
            return 0
        if args.command == "seed":
            return cmd_seed(args)
        if args.command == "token":
            return cmd_token(args)
        if args.command == "mail":
            return cmd_mail(args)
        if args.command == "webhooks":
            return cmd_webhooks(args)
    except DevEnvironmentError as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2
    except Exception as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
