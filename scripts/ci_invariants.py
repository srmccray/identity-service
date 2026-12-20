"""Self-contained SpecOps file-length, ID uniqueness, registry, and link checks for CI."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

_REPO_ROOT_STR = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT_STR not in sys.path:
    sys.path.insert(0, _REPO_ROOT_STR)

from scripts.supply_chain_invariants import find_supply_chain_violations  # noqa: E402

_SOURCE_ROOTS = ("src", "packages", "tests", "portal", "infra", "scripts")
_SOURCE_EXTS = frozenset({".py", ".ts", ".js", ".mjs", ".css", ".html"})
_IGNORE_DIRS = frozenset({"node_modules", ".cdk.out", "__pycache__", ".venv", ".git"})
_ARTIFACT_GROUPS = ("adrs", "product", "backlog", "user_stories")
_ID_RE = re.compile(r"^id:\s*['\"]?([A-Za-z0-9_-]+)['\"]?\s*$", re.MULTILINE)
_FILENAME_NUM_RE = re.compile(r"^(adr|prd|us)-(\d{4})-", re.IGNORECASE)
_MD_LINK_RE = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+[\"'][^\"']*[\"'])?\)")
_EXTERNAL_PREFIXES = ("http://", "https://", "mailto:", "file://")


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


def extract_markdown_links(text: str) -> list[str]:
    """Extract markdown link targets while skipping fenced code blocks."""
    targets: list[str] = []
    in_fence = False
    for line in text.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for match in _MD_LINK_RE.finditer(line):
            targets.append(match.group(1).strip())
    return targets


def find_missing_registry_entries(repo_root: Path) -> list[tuple[str, str, Path]]:
    """Verify every ADR, PRD, and User Story file appears in its REGISTRY.md."""
    project_dir = repo_root / "docs" / "project"
    checks: list[tuple[str, str, tuple[str, ...]]] = [
        ("adrs", "ADR", ("accepted",)),
        ("product", "PRD", ("idea", "shaped", "accepted", "shipped")),
        ("user_stories", "US", ("accepted",)),
    ]
    missing: list[tuple[str, str, Path]] = []
    for group, prefix, subdirs in checks:
        group_dir = project_dir / group
        registry_path = group_dir / "REGISTRY.md"
        if not group_dir.is_dir():
            continue
        registry_text = (
            registry_path.read_text(encoding="utf-8") if registry_path.is_file() else ""
        )
        for subdir in subdirs:
            sub_path = group_dir / subdir
            if not sub_path.is_dir():
                continue
            for md_path in sorted(sub_path.glob(f"{prefix.lower()}-*.md")):
                match = _FILENAME_NUM_RE.match(md_path.name)
                if not match:
                    continue
                token = f"{prefix}-{match.group(2)}"
                if token not in registry_text:
                    missing.append((group, token, md_path.relative_to(repo_root)))
    return missing


def find_broken_doc_links(repo_root: Path) -> list[tuple[Path, str]]:
    """Return relative markdown links under docs/project/ that do not resolve on disk."""
    project_dir = repo_root / "docs" / "project"
    if not project_dir.is_dir():
        return []
    broken: list[tuple[Path, str]] = []
    for md_path in sorted(project_dir.rglob("*.md")):
        text = md_path.read_text(encoding="utf-8")
        for target in extract_markdown_links(text):
            if not target or target.startswith("#") or target.startswith(_EXTERNAL_PREFIXES):
                continue
            rel_part = target.split("#", 1)[0].split("?", 1)[0]
            if not rel_part:
                continue
            resolved = (md_path.parent / rel_part).resolve()
            if not resolved.exists():
                broken.append((md_path.relative_to(repo_root), target))
    return broken


def main(argv: list[str] | None = None, *, repo_root: Path | None = None) -> int:
    """Run CI invariant checks matching SpecOps ADR-0001, ADR-0002, and ADR-0017 guardrails."""
    parser = argparse.ArgumentParser(description="Run standalone CI invariant checks.")
    parser.add_argument("--file-limits", action="store_true")
    parser.add_argument("--numbering", action="store_true")
    parser.add_argument("--registries", action="store_true")
    parser.add_argument("--links", action="store_true")
    parser.add_argument("--supply-chain", action="store_true")
    parser.add_argument("--max-lines", type=int, default=499)
    args = parser.parse_args(argv)

    root = repo_root if repo_root is not None else Path(__file__).resolve().parent.parent
    run_all = not (args.file_limits or args.numbering or args.registries or args.links or args.supply_chain)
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

    if run_all or args.registries:
        missing = find_missing_registry_entries(root)
        if missing:
            for group, token, path in missing:
                sys.stderr.write(f"Missing registry entry {token} in {group}/REGISTRY.md ({path})\n")
            exit_code = 1
        else:
            sys.stdout.write("OK: all ADR, PRD, and User Story registries are complete\n")

    if run_all or args.links:
        broken = find_broken_doc_links(root)
        if broken:
            for path, target in broken:
                sys.stderr.write(f"Broken relative link in {path}: {target}\n")
            exit_code = 1
        else:
            sys.stdout.write("OK: all relative Markdown links under docs/project/ resolve\n")

    if run_all or args.supply_chain:
        sc_violations = find_supply_chain_violations(root)
        if sc_violations:
            for violation in sc_violations:
                sys.stderr.write(f"Supply-chain invariant violation: {violation}\n")
            exit_code = 1
        else:
            sys.stdout.write("OK: all supply-chain pinning and zero-CDN invariants pass\n")

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
