"""Tests for standalone scripts/ci_invariants.py CI checks."""

from __future__ import annotations

from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import ci_invariants  # noqa: E402


def test_repo_passes_ci_invariants() -> None:
    assert ci_invariants.main(["--file-limits", "--numbering"], repo_root=REPO_ROOT) == 0


def test_ci_invariants_detects_oversized_file_and_duplicate_id(tmp_path: Path) -> None:
    src_dir = tmp_path / "src"
    src_dir.mkdir(parents=True)
    big_file = src_dir / "too_long.py"
    big_file.write_text("\n".join("x = 1" for _ in range(505)), encoding="utf-8")

    tasks_dir = tmp_path / "docs" / "project" / "backlog" / "refined"
    tasks_dir.mkdir(parents=True)
    (tasks_dir / "a.md").write_text("---\nid: '0001'\n---\n# A\n", encoding="utf-8")
    (tasks_dir / "b.md").write_text("---\nid: '0001'\n---\n# B\n", encoding="utf-8")

    assert ci_invariants.main(["--file-limits"], repo_root=tmp_path) == 1
    assert ci_invariants.main(["--numbering"], repo_root=tmp_path) == 1
