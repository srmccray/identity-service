"""Tests and Hypothesis invariants for platform_ci.invariants (TASK-0025, TASK-0076)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st
from platform_ci.cli.main import main
from platform_ci.core import InvariantsConfig
from platform_ci.invariants import check_markdown_links, check_registries_and_priority

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_repo_passes_ci_invariants() -> None:
    assert main(["invariants", "--all", "--repo-root", str(REPO_ROOT)]) == 0


def test_ci_invariants_detects_oversized_file_and_duplicate_id(tmp_path: Path) -> None:
    src_dir = tmp_path / "src"
    src_dir.mkdir(parents=True)
    big_file = src_dir / "too_long.py"
    big_file.write_text("\n".join("x = 1" for _ in range(505)), encoding="utf-8")

    tasks_dir = tmp_path / "docs" / "project" / "backlog" / "refined"
    tasks_dir.mkdir(parents=True)
    (tasks_dir / "a.md").write_text("---\nid: '0001'\n---\n# A\n", encoding="utf-8")
    (tasks_dir / "b.md").write_text("---\nid: '0001'\n---\n# B\n", encoding="utf-8")

    assert main(["invariants", "--all", "--repo-root", str(tmp_path)]) == 1
    assert main(["invariants", "--ids", "--repo-root", str(tmp_path)]) == 1


def test_ci_invariants_detects_missing_registry_entry_and_broken_link(tmp_path: Path) -> None:
    stories_dir = tmp_path / "docs" / "project" / "user_stories"
    accepted_dir = stories_dir / "accepted"
    accepted_dir.mkdir(parents=True)
    (stories_dir / "REGISTRY.md").write_text("# Registry\n", encoding="utf-8")
    (accepted_dir / "us-0099-sample.md").write_text(
        "# US-0099\nSee [PRD](../../product/accepted/missing.md)\n"
        "```markdown\n[ignored](does-not-exist.md)\n```\n",
        encoding="utf-8",
    )

    missing = check_registries_and_priority(tmp_path)
    assert any("US-0099" in f.message for f in missing)
    assert main(["invariants", "--registries", "--repo-root", str(tmp_path)]) == 1

    broken = check_markdown_links(tmp_path)
    assert any("../../product/accepted/missing.md" in f.message for f in broken)
    assert main(["invariants", "--links", "--repo-root", str(tmp_path)]) == 1


@settings(max_examples=40, deadline=None)
@given(slug=st.from_regex(r"[a-z][a-z0-9-]{2,14}", fullmatch=True))
def test_extract_markdown_links_skips_fences_and_keeps_inline_links(slug: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        docs_dir = Path(tmp) / f"doc_{slug}" / "docs"
        docs_dir.mkdir(parents=True, exist_ok=True)
        (docs_dir / f"{slug}.md").write_text("# Target\n", encoding="utf-8")
        (docs_dir / "index.md").write_text(
            f"See [real]({slug}.md) and [ext](https://example.com/{slug}) and [anc](#{slug}).\n"
            "```md\n"
            f"[fenced](fenced-{slug}.md)\n"
            "```\n",
            encoding="utf-8",
        )
        assert InvariantsConfig().max_lines == 499
        assert check_markdown_links(docs_dir.parent) == []
