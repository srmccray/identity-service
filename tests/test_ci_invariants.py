"""Tests and Hypothesis invariants for standalone scripts/ci_invariants.py (TASK-0025)."""

from __future__ import annotations

import sys
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import ci_invariants  # noqa: E402


def test_repo_passes_ci_invariants() -> None:
    assert (
        ci_invariants.main(
            ["--file-limits", "--numbering", "--registries", "--links"],
            repo_root=REPO_ROOT,
        )
        == 0
    )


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

    missing = ci_invariants.find_missing_registry_entries(tmp_path)
    assert len(missing) == 1
    assert missing[0][1] == "US-0099"
    assert ci_invariants.main(["--registries"], repo_root=tmp_path) == 1

    broken = ci_invariants.find_broken_doc_links(tmp_path)
    assert len(broken) == 1
    assert broken[0][1] == "../../product/accepted/missing.md"
    assert ci_invariants.main(["--links"], repo_root=tmp_path) == 1


@settings(max_examples=40, deadline=None)
@given(slug=st.from_regex(r"[a-z][a-z0-9-]{2,14}", fullmatch=True))
def test_extract_markdown_links_skips_fences_and_keeps_inline_links(slug: str) -> None:
    doc = (
        f"See [real]({slug}.md) and [ext](https://example.com/{slug}) and [anc](#{slug}).\n"
        "```md\n"
        f"[fenced](fenced-{slug}.md)\n"
        "```\n"
    )
    links = ci_invariants.extract_markdown_links(doc)
    assert f"{slug}.md" in links
    assert f"fenced-{slug}.md" not in links
