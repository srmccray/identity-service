"""Alembic migration graph invariants, round-trip checks, and URL normalization properties (TASK-0021)."""

from __future__ import annotations

import os
import sqlite3
import string
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest
from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from hypothesis import given, settings
from hypothesis import strategies as st

from alembic import command as alembic_command
from core.database import prepare_async_database_url

REPO_ROOT = Path(__file__).resolve().parent.parent
MAX_REVISION_ID_LEN = 32


def validate_revision_ids(revision_ids: list[str], *, max_len: int = MAX_REVISION_ID_LEN) -> list[str]:
    """Return invalid revision IDs that are empty or exceed PostgreSQL VARCHAR(32)."""
    return [rev for rev in revision_ids if not rev or len(rev) > max_len]


def _make_alembic_config(db_url: str | None = None) -> AlembicConfig:
    cfg = AlembicConfig(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    if db_url is not None:
        cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def test_alembic_revisions_respect_postgres_length_single_head_and_callables() -> None:
    cfg = _make_alembic_config()
    script_dir = ScriptDirectory.from_config(cfg)

    heads = script_dir.get_heads()
    assert len(heads) == 1, f"Expected strictly one Alembic head, found: {heads}"

    revisions = list(script_dir.walk_revisions())
    assert revisions, "Expected at least one Alembic revision"

    rev_ids = [rev.revision for rev in revisions]
    assert validate_revision_ids(rev_ids) == [], f"Revision IDs exceed {MAX_REVISION_ID_LEN} chars: {rev_ids}"
    rev_id_set = set(rev_ids)

    for rev in revisions:
        assert callable(getattr(rev.module, "upgrade", None)), f"{rev.revision} missing upgrade()"
        assert callable(getattr(rev.module, "downgrade", None)), f"{rev.revision} missing downgrade()"
        down = rev.down_revision
        if down is None:
            continue
        parents = (down,) if isinstance(down, str) else tuple(down)
        for parent in parents:
            assert parent in rev_id_set, f"Orphan down_revision {parent} referenced by {rev.revision}"


def test_alembic_upgrade_downgrade_upgrade_round_trip_sqlite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / "roundtrip.db"
    db_url = f"sqlite+aiosqlite:///{db_path}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    cfg = _make_alembic_config(db_url)

    alembic_command.upgrade(cfg, "head")
    with sqlite3.connect(db_path) as conn:
        tables_after_up = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
    assert {"users", "audit_events", "oauth_clients", "webhook_outbox"}.issubset(tables_after_up)

    alembic_command.downgrade(cfg, "base")
    with sqlite3.connect(db_path) as conn:
        tables_after_down = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
    assert "users" not in tables_after_down
    assert "audit_events" not in tables_after_down
    assert "oauth_clients" not in tables_after_down

    alembic_command.upgrade(cfg, "head")
    with sqlite3.connect(db_path) as conn:
        tables_after_reup = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
    assert tables_after_up == tables_after_reup


@pytest.mark.skipif(
    not os.environ.get("POSTGRES_TEST_URL"),
    reason="POSTGRES_TEST_URL not set; executed in PostgreSQL CI job",
)
def test_alembic_upgrade_downgrade_upgrade_round_trip_postgres(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pg_url = os.environ["POSTGRES_TEST_URL"]
    monkeypatch.setenv("DATABASE_URL", pg_url)
    monkeypatch.setenv("DATABASE_URL_UNPOOLED", pg_url)
    cfg = _make_alembic_config()

    alembic_command.upgrade(cfg, "head")
    alembic_command.downgrade(cfg, "base")
    alembic_command.upgrade(cfg, "head")


@settings(max_examples=50, deadline=None)
@given(
    scheme=st.sampled_from(["postgres", "postgresql", "postgresql+asyncpg"]),
    user=st.from_regex(r"[a-z][a-z0-9_]{1,8}", fullmatch=True),
    host=st.from_regex(r"[a-z]{2,8}\.example\.com", fullmatch=True),
    db=st.from_regex(r"[a-z][a-z0-9_]{1,8}", fullmatch=True),
    sslmode=st.sampled_from(["require", "verify-ca", "verify-full", "prefer", ""]),
    include_channel_binding=st.booleans(),
    extra_param=st.from_regex(r"[a-z]{2,6}", fullmatch=True),
)
def test_prepare_async_database_url_normalizes_and_is_idempotent(
    scheme: str,
    user: str,
    host: str,
    db: str,
    sslmode: str,
    include_channel_binding: bool,
    extra_param: str,
) -> None:
    query_parts = [f"application_name={extra_param}"]
    if sslmode:
        query_parts.append(f"sslmode={sslmode}")
    if include_channel_binding:
        query_parts.append("channel_binding=require")
    raw = f"{scheme}://{user}:pw@{host}/{db}?{'&'.join(query_parts)}"

    normalized, connect_args = prepare_async_database_url(raw)
    parts = urlsplit(normalized)
    assert parts.scheme == "postgresql+asyncpg"
    assert parts.username == user
    assert parts.hostname == host
    assert parts.path == f"/{db}"

    remaining_keys = {k.lower() for k, _ in parse_qsl(parts.query)}
    assert "sslmode" not in remaining_keys
    assert "channel_binding" not in remaining_keys
    assert "application_name" in remaining_keys
    if sslmode:
        assert connect_args.get("ssl") is True

    re_normalized, re_args = prepare_async_database_url(normalized)
    assert re_normalized == normalized
    assert re_args == {}


@settings(max_examples=50, deadline=None)
@given(rev=st.text(alphabet=string.ascii_lowercase + string.digits + "_", min_size=0, max_size=64))
def test_validate_revision_ids_property(rev: str) -> None:
    invalid = validate_revision_ids([rev], max_len=MAX_REVISION_ID_LEN)
    if 1 <= len(rev) <= MAX_REVISION_ID_LEN:
        assert invalid == []
    else:
        assert invalid == [rev]
