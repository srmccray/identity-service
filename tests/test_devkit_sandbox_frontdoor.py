"""Blackbox frontdoor tests for local Postgres resolver, dev CLI, and worktree isolation."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from composition.app import create_app
from core.config import Settings
from devkit.database import derive_worktree_db_name, resolve_database_config
from devkit.keys import ensure_persistent_keyring, select_worktree_port
from devkit.sandbox import prepare_sandbox

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts import dev as dev_cli  # noqa: E402
from scripts.supply_chain_invariants import find_unpinned_docker_images  # noqa: E402


def test_compose_dev_passes_supply_chain_digest_check(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    assert find_unpinned_docker_images(repo_root) == []

    bad_compose = tmp_path / "compose.dev.yml"
    bad_compose.write_text("services:\n  db:\n    image: postgres:16\n", encoding="utf-8")
    violations = find_unpinned_docker_images(tmp_path)
    assert len(violations) == 1
    assert "unpinned compose image" in violations[0]


def test_resolve_database_config_defaults_to_local_postgres_per_worktree(tmp_path: Path) -> None:
    wt_a = tmp_path / "worktree-a"
    wt_b = tmp_path / "worktree-b"
    wt_a.mkdir()
    wt_b.mkdir()

    cfg_a = resolve_database_config(worktree_root=wt_a)
    cfg_b = resolve_database_config(worktree_root=wt_b)
    assert cfg_a.mode == "postgres"
    assert cfg_a.database_url.startswith("postgresql+asyncpg://identity@127.0.0.1:54329/")
    assert cfg_a.db_name != cfg_b.db_name
    assert cfg_a.db_name == derive_worktree_db_name(wt_a)

    sqlite_cfg = resolve_database_config(db_mode="sqlite", worktree_root=wt_a)
    assert sqlite_cfg.mode == "sqlite"
    assert sqlite_cfg.database_url.startswith("sqlite+aiosqlite:///")

    custom_cfg = resolve_database_config(
        worktree_root=wt_a,
        explicit_database_url="postgresql+asyncpg://u@127.0.0.1:5432/custom",
    )
    assert custom_cfg.mode == "custom"


def test_persistent_keyring_survives_reload_and_worktrees_get_distinct_ports(
    tmp_path: Path,
) -> None:
    wt_a = tmp_path / "wt-alpha"
    wt_b = tmp_path / "wt-beta"
    wt_a.mkdir()
    wt_b.mkdir()

    state_a, env_a = prepare_sandbox(wt_a, db_mode="sqlite", provision_db=False)
    state_b, _ = prepare_sandbox(wt_b, db_mode="sqlite", provision_db=False)
    assert state_a.port != state_b.port
    assert state_a.issuer != state_b.issuer
    assert state_a.database_name != state_b.database_name

    # Mint token before simulated --reload
    app_before = create_app(
        Settings(
            _env_file=None,
            app_env="local",
            issuer=env_a["ISSUER"],
            database_url="sqlite+aiosqlite:///:memory:",
            ed25519_signing_keys_json=env_a["ED25519_SIGNING_KEYS_JSON"],
        ),
        mount_portal=False,
    )
    token = app_before.state.keyring.mint_access_token(sub="user-1", aud="local-app")

    # Reloaded app reads persisted keyring from .local/dev_signing_keys.json
    reloaded_ring, _ = ensure_persistent_keyring(wt_a / ".local", issuer=state_a.issuer)
    app_after = create_app(
        Settings(
            _env_file=None,
            app_env="local",
            issuer=state_a.issuer,
            database_url="sqlite+aiosqlite:///:memory:",
        ),
        keyring=reloaded_ring,
        mount_portal=False,
    )
    jwks = TestClient(app_after).get("/.well-known/jwks.json").json()
    assert jwks["keys"][0]["kid"] == state_a.active_kid
    claims = app_after.state.keyring.verify_token(token, audience="local-app")
    assert claims["iss"] == state_a.issuer
    assert claims["sub"] == "user-1"


def test_select_worktree_port_avoids_occupied_ports(tmp_path: Path) -> None:
    first = select_worktree_port(tmp_path)
    second = select_worktree_port(tmp_path, occupied_ports={first})
    assert first != second


def test_dev_cli_up_doctor_reset_round_trip(tmp_path: Path, capsys) -> None:
    rc = dev_cli.main(
        [
            "up",
            "--worktree",
            str(tmp_path),
            "--db",
            "sqlite",
            "--skip-migrations",
            "--check-only",
            "--json",
        ]
    )
    assert rc == 0
    up_out = json.loads(capsys.readouterr().out)
    assert up_out["status"] == "ready"
    assert up_out["db_mode"] == "sqlite"

    # Simulate migrated SQLite file so doctor reports ok=True
    (tmp_path / ".local" / "dev.db").touch()
    rc_doc = dev_cli.main(
        ["doctor", "--worktree", str(tmp_path), "--db", "sqlite", "--json"]
    )
    assert rc_doc == 0
    doc_out = json.loads(capsys.readouterr().out)
    assert doc_out["ok"] is True
    assert doc_out["active_kid"] == up_out["active_kid"]

    rc_rst = dev_cli.main(
        ["reset", "--worktree", str(tmp_path), "--db", "sqlite", "--all", "--json"]
    )
    assert rc_rst == 0
    rst_out = json.loads(capsys.readouterr().out)
    assert rst_out["reset"] is True
    assert rst_out["keys_rotated"] is True
    assert sys.version_info >= (3, 13)
