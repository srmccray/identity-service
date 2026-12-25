"""Blackbox CLI tests for platform-ci managed git hooks and host isolation (TASK-0080, TASK-0083)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from platform_ci.cli.main import main as platform_main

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


def _init_temp_repo(repo_dir: Path) -> None:
    env = _clean_git_env()
    subprocess.run(["git", "init", "-b", "main", str(repo_dir)], check=True, capture_output=True, env=env)
    subprocess.run(["git", "-C", str(repo_dir), "config", "user.email", "test@example.com"], check=True, env=env)
    subprocess.run(["git", "-C", str(repo_dir), "config", "user.name", "Test User"], check=True, env=env)


def test_install_hooks_installs_and_verifies_temp_repo(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_temp_repo(repo)

    assert platform_main(["hooks", "--check", "--repo", str(repo)]) != 0
    assert platform_main(["hooks", "install", "--repo", str(repo)]) == 0
    assert platform_main(["hooks", "--check", "--repo", str(repo)]) == 0
    for hook_name in ("pre-commit", "commit-msg", "pre-push"):
        assert (repo / ".git" / "hooks" / hook_name).is_file()


def test_pre_commit_blocks_invalid_shell_syntax(tmp_path: Path) -> None:
    env = _clean_git_env()
    repo = tmp_path / "repo"
    _init_temp_repo(repo)
    assert platform_main(["hooks", "install", "--repo", str(repo)]) == 0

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
    assert platform_main(["hooks", "install", "--repo", str(repo)]) == 0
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
