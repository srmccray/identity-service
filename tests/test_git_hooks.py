"""Blackbox tests for scripts/install_hooks.sh and managed git hooks (TASK-0023)."""

from __future__ import annotations

import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
INSTALL_SCRIPT = REPO_ROOT / "scripts" / "install_hooks.sh"


def _init_temp_repo(repo_dir: Path) -> None:
    subprocess.run(["git", "init", "-b", "main", str(repo_dir)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo_dir), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(repo_dir), "config", "user.name", "Test User"], check=True)


def test_install_hooks_installs_and_verifies_temp_repo(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_temp_repo(repo)

    before = subprocess.run(
        ["bash", str(INSTALL_SCRIPT), "--repo", str(repo), "--check"],
        capture_output=True,
        text=True,
    )
    assert before.returncode == 1

    install = subprocess.run(
        ["bash", str(INSTALL_SCRIPT), "--repo", str(repo)],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "Installed SpecOps" in install.stdout

    after = subprocess.run(
        ["bash", str(INSTALL_SCRIPT), "--repo", str(repo), "--check"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "OK:" in after.stdout


def test_pre_commit_blocks_invalid_shell_syntax(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_temp_repo(repo)
    subprocess.run(["bash", str(INSTALL_SCRIPT), "--repo", str(repo)], check=True, capture_output=True)

    bad_sh = repo / "broken.sh"
    bad_sh.write_text("#!/usr/bin/env bash\nif true; then\n  echo oops\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "broken.sh"], check=True)

    hook = repo / ".git" / "hooks" / "pre-commit"
    res = subprocess.run([str(hook)], cwd=repo, capture_output=True, text=True)
    assert res.returncode != 0
    assert "Shell Syntax Violation" in res.stderr


def test_pre_commit_blocks_backlog_edit_on_feature_branch(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_temp_repo(repo)
    subprocess.run(["bash", str(INSTALL_SCRIPT), "--repo", str(repo)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "checkout", "-b", "feat/test-branch"], check=True, capture_output=True)

    backlog_file = repo / "docs" / "project" / "backlog" / "note.md"
    backlog_file.parent.mkdir(parents=True)
    backlog_file.write_text("illegal edit\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "docs/project/backlog/note.md"], check=True)

    hook = repo / ".git" / "hooks" / "pre-commit"
    res = subprocess.run([str(hook)], cwd=repo, capture_output=True, text=True)
    assert res.returncode != 0
    assert "ADR-0005" in res.stderr
