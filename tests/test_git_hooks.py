"""Blackbox tests for platform_ci.scaffold.hooks and managed git hooks (TASK-0023, TASK-0076, TASK-0080)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from platform_ci.scaffold import install_git_hooks

_GIT_ENV_VARS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_QUARANTINE_PATH",
)


def _clean_git_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in _GIT_ENV_VARS}


@pytest.fixture(autouse=True)
def _strip_inherited_git_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in _GIT_ENV_VARS:
        monkeypatch.delenv(var, raising=False)


def _init_temp_repo(repo_dir: Path) -> None:
    env = _clean_git_env()
    subprocess.run(["git", "init", "-b", "main", str(repo_dir)], check=True, capture_output=True, env=env)
    subprocess.run(["git", "-C", str(repo_dir), "config", "user.email", "test@example.com"], check=True, env=env)
    subprocess.run(["git", "-C", str(repo_dir), "config", "user.name", "Test User"], check=True, env=env)


def test_install_hooks_installs_and_verifies_temp_repo(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_temp_repo(repo)

    before = install_git_hooks(repo, check_only=True)
    assert before.compliant is False

    install = install_git_hooks(repo)
    assert install.compliant is True
    assert set(install.installed) == {"pre-commit", "commit-msg", "pre-push"}

    after = install_git_hooks(repo, check_only=True)
    assert after.compliant is True
    assert after.drifted == ()


def test_pre_commit_blocks_invalid_shell_syntax(tmp_path: Path) -> None:
    env = _clean_git_env()
    repo = tmp_path / "repo"
    _init_temp_repo(repo)
    install_git_hooks(repo)

    bad_sh = repo / "broken.sh"
    bad_sh.write_text("#!/usr/bin/env bash\nif true; then\n  echo oops\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "broken.sh"], check=True, env=env)

    hook = repo / ".git" / "hooks" / "pre-commit"
    res = subprocess.run([str(hook)], cwd=repo, capture_output=True, text=True, env=env)
    assert res.returncode != 0
    assert "Shell Syntax Violation" in res.stderr


def test_pre_commit_blocks_backlog_edit_on_feature_branch(tmp_path: Path) -> None:
    env = _clean_git_env()
    repo = tmp_path / "repo"
    _init_temp_repo(repo)
    install_git_hooks(repo)
    subprocess.run(
        ["git", "-C", str(repo), "checkout", "-b", "feat/test-branch"],
        check=True,
        capture_output=True,
        env=env,
    )

    backlog_file = repo / "docs" / "project" / "backlog" / "note.md"
    backlog_file.parent.mkdir(parents=True)
    backlog_file.write_text("illegal edit\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "docs/project/backlog/note.md"], check=True, env=env)

    hook = repo / ".git" / "hooks" / "pre-commit"
    res = subprocess.run([str(hook)], cwd=repo, capture_output=True, text=True, env=env)
    assert res.returncode != 0
    assert "ADR-0005" in res.stderr


def test_hook_tests_leave_host_repo_unchanged_when_git_dir_is_set(tmp_path: Path) -> None:
    host = tmp_path / "host"
    _init_temp_repo(host)
    config_before = (host / ".git" / "config").read_bytes()
    branches_before = subprocess.run(
        ["git", "-C", str(host), "branch", "--list"],
        check=True,
        capture_output=True,
        text=True,
        env=_clean_git_env(),
    ).stdout

    env = {
        **os.environ,
        "GIT_DIR": str(host / ".git"),
        "GIT_WORK_TREE": str(host),
    }
    res = subprocess.run(
        [sys.executable, "-m", "pytest", __file__, "-k", "not leave_host_repo_unchanged"],
        capture_output=True,
        text=True,
        env=env,
    )
    assert res.returncode == 0, res.stdout + res.stderr
    assert (host / ".git" / "config").read_bytes() == config_before
    branches_after = subprocess.run(
        ["git", "-C", str(host), "branch", "--list"],
        check=True,
        capture_output=True,
        text=True,
        env=_clean_git_env(),
    ).stdout
    assert branches_after == branches_before
