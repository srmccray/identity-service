"""Self-contained SpecOps file-length (<500 lines) and ID uniqueness checks for CI."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

_SOURCE_ROOTS = ("src", "packages", "tests", "portal", "infra", "scripts")
_SOURCE_EXTS = frozenset({".py", ".ts", ".js", ".mjs", ".css", ".html"})
_IGNORE_DIRS = frozenset({"node_modules", ".cdk.out", "__pycache__", ".venv", ".git"})
_ARTIFACT_GROUPS = ("adrs", "product", "backlog", "user_stories")
_ID_RE = re.compile(r"^id:\s*['\"]?([A-Za-z0-9_-]+)['\"]?\s*$", re.MULTILINE)


def find_oversized_files(repo_root: Path, *, max_lines: int = 499) -> list[tuple[Path, int]]:
    """Return all source/test files exceeding max_lines (ADR-0002 <500 hard limit)."""
    violations: list[tuple[Path, int]] = []
    for root_name in _SOURCE_ROOTS:
        root_dir = repo_root / root_name
        if not root_dir.is_dir():
            continue
        for file_path in sorted(root_dir.rglob("*")):
            if not file_path.is_file() or file_path.suffix not in _SOURCE_EXTS:
                continue
            if any(part in _IGNORE_DIRS for part in file_path.parts):
                continue
            line_count = len(file_path.read_text(encoding="utf-8").splitlines())
            if line_count > max_lines:
                violations.append((file_path.relative_to(repo_root), line_count))
    return violations


def find_duplicate_ids(repo_root: Path) -> list[tuple[str, str, list[Path]]]:
    """Return any duplicate artifact frontmatter IDs within each project doc group."""
    duplicates: list[tuple[str, str, list[Path]]] = []
    project_dir = repo_root / "docs" / "project"
    for group in _ARTIFACT_GROUPS:
        group_dir = project_dir / group
        if not group_dir.is_dir():
            continue
        seen: dict[str, list[Path]] = {}
        for md_path in sorted(group_dir.rglob("*.md")):
            text = md_path.read_text(encoding="utf-8")
            if not text.startswith("---"):
                continue
            parts = text.split("---", 2)
            if len(parts) < 3:
                continue
            match = _ID_RE.search(parts[1])
            if not match:
                continue
            art_id = match.group(1).strip()
            seen.setdefault(art_id, []).append(md_path.relative_to(repo_root))
        for art_id, paths in seen.items():
            if len(paths) > 1:
                duplicates.append((group, art_id, paths))
    return duplicates


def main(argv: list[str] | None = None, *, repo_root: Path | None = None) -> int:
    """Run CI invariant checks matching SpecOps ADR-0001 and ADR-0002 guardrails."""
    parser = argparse.ArgumentParser(description="Run standalone CI invariant checks.")
    parser.add_argument("--file-limits", action="store_true")
    parser.add_argument("--numbering", action="store_true")
    parser.add_argument("--max-lines", type=int, default=499)
    args = parser.parse_args(argv)

    root = repo_root if repo_root is not None else Path(__file__).resolve().parent.parent
    run_all = not args.file_limits and not args.numbering
    exit_code = 0

    if run_all or args.file_limits:
        oversized = find_oversized_files(root, max_lines=args.max_lines)
        if oversized:
            for path, count in oversized:
                sys.stderr.write(f"File length violation (> {args.max_lines}): {path} ({count})\n")
            exit_code = 1
        else:
            sys.stdout.write("OK: all source files satisfy <500 line limit\n")

    if run_all or args.numbering:
        duplicates = find_duplicate_ids(root)
        if duplicates:
            for group, art_id, paths in duplicates:
                sys.stderr.write(f"Duplicate ID {art_id} in {group}: {paths}\n")
            exit_code = 1
        else:
            sys.stdout.write("OK: all SpecOps artifact IDs are unique\n")

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
