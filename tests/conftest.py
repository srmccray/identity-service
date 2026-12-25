"""Suite-wide pytest fixtures for repository and environment isolation."""

from __future__ import annotations

import pytest

_GIT_ENV_VARS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_QUARANTINE_PATH",
)


@pytest.fixture(autouse=True)
def _strip_inherited_git_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent inherited git hook env vars from redirecting temp-repo git commands."""
    for var in _GIT_ENV_VARS:
        monkeypatch.delenv(var, raising=False)
