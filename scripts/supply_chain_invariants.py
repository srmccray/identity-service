"""Automated supply-chain pinning and zero-CDN invariant checks (ADR-0011, ADR-0020)."""

from __future__ import annotations

import json
import re
from pathlib import Path

_ACTION_SHA_RE = re.compile(r"@[0-9a-f]{40}(?:\s|$|#)")
_DOCKER_DIGEST_RE = re.compile(r"@sha256:[0-9a-f]{64}(?:\s|$)")
_RANGE_PIN_RE = re.compile(r"^(?:[~^*]|>=|<=|>|<|latest\b|\*)", re.IGNORECASE)
_USES_RE = re.compile(r"^\s*(?:-\s*)?uses:\s*['\"]?([^'\"#\s]+)['\"]?")
_VERSION_LATEST_RE = re.compile(r"^\s*version:\s*['\"]?latest['\"]?\s*(?:#.*)?$", re.IGNORECASE)
_DOCKER_FROM_RE = re.compile(r"^\s*FROM\s+(?:--platform=\S+\s+)?(\S+)", re.IGNORECASE)
_DOCKER_COPY_FROM_RE = re.compile(r"^\s*COPY\s+.*--from=(\S+)", re.IGNORECASE)
_WF_IMAGE_RE = re.compile(r"^\s*(?:-\s*)?image:\s*['\"]?([^'\"#\s]+)['\"]?")
_DOCKER_RUN_IMG_RE = re.compile(r"^\s*(?:-\s*)?([a-z0-9._/-]+:[a-z0-9._-]+(?:@sha256:[0-9a-f]+)?)\s+image\b", re.IGNORECASE)
_UVX_RE = re.compile(r"(?<![A-Za-z0-9_/-])uvx\s+")
_CDN_SCRIPT_RE = re.compile(r"<script\b[^>]*\bsrc=['\"]https?://", re.IGNORECASE)
_CDN_LINK_RE = re.compile(r"<link\b[^>]*\bhref=['\"]https?://", re.IGNORECASE)


def is_sha_pinned_action(action_ref: str) -> bool:
    """Return True if a GitHub Action reference is pinned to a 40-char hex SHA or local path."""
    ref = action_ref.strip()
    if ref.startswith("./") or ref.startswith("docker://"):
        return ref.startswith("./") or bool(_DOCKER_DIGEST_RE.search(ref))
    return bool(_ACTION_SHA_RE.search(ref))


def is_digest_pinned_image(image_ref: str) -> bool:
    """Return True if a container image reference includes an immutable @sha256 digest."""
    return bool(_DOCKER_DIGEST_RE.search(image_ref.strip()))


def is_exact_npm_version(spec: str) -> bool:
    """Return True if an npm dependency specifier is an exact version (no ranges or latest)."""
    val = spec.strip()
    if not val or _RANGE_PIN_RE.match(val):
        return False
    return bool(re.match(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$", val))


def find_unpinned_github_actions(repo_root: Path) -> list[str]:
    """Check all .github/workflows/*.yml files for SHA-pinned uses and no version: latest."""
    violations: list[str] = []
    wf_dir = repo_root / ".github" / "workflows"
    if not wf_dir.is_dir():
        return violations
    for wf in sorted(wf_dir.glob("*.yml")):
        rel = wf.relative_to(repo_root)
        for line_no, line in enumerate(wf.read_text(encoding="utf-8").splitlines(), 1):
            stripped = line.lstrip()
            if stripped.startswith("#"):
                continue
            m_uses = _USES_RE.match(line)
            if m_uses:
                ref = m_uses.group(1)
                if not is_sha_pinned_action(ref):
                    violations.append(f"{rel}:{line_no}: unpinned GitHub Action '{ref}' (must use 40-char SHA)")
            if _VERSION_LATEST_RE.match(line):
                violations.append(f"{rel}:{line_no}: floating version 'latest' is forbidden")
    return violations


def find_unpinned_docker_images(repo_root: Path) -> list[str]:
    """Check Dockerfile and workflow image references for @sha256 digests and wheel hash enforcement."""
    violations: list[str] = []
    dockerfile = repo_root / "Dockerfile"
    if dockerfile.is_file():
        stages: set[str] = set()
        text = dockerfile.read_text(encoding="utf-8")
        for line_no, line in enumerate(text.splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            m_from = _DOCKER_FROM_RE.match(line)
            if m_from:
                img = m_from.group(1)
                if not is_digest_pinned_image(img):
                    violations.append(f"Dockerfile:{line_no}: unpinned base image '{img}'")
                m_as = re.search(r"\bAS\s+(\S+)", line, re.IGNORECASE)
                if m_as:
                    stages.add(m_as.group(1).lower())
            m_copy = _DOCKER_COPY_FROM_RE.match(line)
            if m_copy:
                src = m_copy.group(1)
                if src.lower() not in stages and not is_digest_pinned_image(src):
                    violations.append(f"Dockerfile:{line_no}: unpinned COPY --from image '{src}'")
        if "--no-hashes" in text:
            violations.append("Dockerfile: '--no-hashes' is forbidden; keep cryptographic wheel hashes")
        if "uv pip install" in text and "--require-hashes" not in text:
            violations.append("Dockerfile: 'uv pip install' must pass '--require-hashes'")

    wf_dir = repo_root / ".github" / "workflows"
    if wf_dir.is_dir():
        for wf in sorted(wf_dir.glob("*.yml")):
            rel = wf.relative_to(repo_root)
            for line_no, line in enumerate(wf.read_text(encoding="utf-8").splitlines(), 1):
                if line.lstrip().startswith("#"):
                    continue
                m_img = _WF_IMAGE_RE.match(line)
                if m_img and not is_digest_pinned_image(m_img.group(1)):
                    violations.append(f"{rel}:{line_no}: unpinned service image '{m_img.group(1)}'")
                m_run = _DOCKER_RUN_IMG_RE.match(line)
                if m_run and not is_digest_pinned_image(m_run.group(1)):
                    violations.append(f"{rel}:{line_no}: unpinned docker image '{m_run.group(1)}'")

    compose_files = sorted(
        list(repo_root.glob("*compose*.yml")) + list(repo_root.glob("*compose*.yaml"))
    )
    for compose_file in compose_files:
        rel = compose_file.relative_to(repo_root)
        for line_no, line in enumerate(compose_file.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            m_img = _WF_IMAGE_RE.match(line)
            if m_img and not is_digest_pinned_image(m_img.group(1)):
                violations.append(f"{rel}:{line_no}: unpinned compose image '{m_img.group(1)}'")
    return violations


def find_unpinned_node_deps(repo_root: Path) -> list[str]:
    """Verify infra/package.json exact pins, committed package-lock.json, and .npmrc guards."""
    violations: list[str] = []
    infra_dir = repo_root / "infra"
    pkg_json = infra_dir / "package.json"
    if not pkg_json.is_file():
        return violations
    data = json.loads(pkg_json.read_text(encoding="utf-8"))
    for section in ("dependencies", "devDependencies"):
        deps = data.get(section, {})
        if isinstance(deps, dict):
            for name, spec in deps.items():
                if not is_exact_npm_version(str(spec)):
                    violations.append(f"infra/package.json: non-exact {section} pin '{name}': '{spec}'")
    if not (infra_dir / "package-lock.json").is_file():
        violations.append("infra/package-lock.json: missing committed lockfile")
    npmrc = infra_dir / ".npmrc"
    if not npmrc.is_file():
        violations.append("infra/.npmrc: missing script/pin guard file")
    else:
        txt = npmrc.read_text(encoding="utf-8")
        for req in ("ignore-scripts=true", "save-exact=true", "package-lock=true"):
            if req not in txt:
                violations.append(f"infra/.npmrc: missing '{req}'")
    return violations


def find_unpinned_uvx_calls(repo_root: Path) -> list[str]:
    """Verify zero bare uvx tool invocations exist in workflows, hooks, or specops.toml."""
    violations: list[str] = []
    targets: list[Path] = []
    wf_dir = repo_root / ".github" / "workflows"
    if wf_dir.is_dir():
        targets.extend(sorted(wf_dir.glob("*.yml")))
    hooks_dir = repo_root / "scripts" / "hooks"
    if hooks_dir.is_dir():
        targets.extend(p for p in sorted(hooks_dir.iterdir()) if p.is_file())
    specops = repo_root / "specops.toml"
    if specops.is_file():
        targets.append(specops)

    for path in targets:
        rel = path.relative_to(repo_root)
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            if _UVX_RE.search(line):
                violations.append(f"{rel}:{line_no}: unpinned 'uvx' call (use 'uv run' with locked dev tool)")
    return violations


def find_external_portal_cdn_assets(repo_root: Path) -> list[str]:
    """Verify portal HTML files load zero external CDN scripts or stylesheets."""
    violations: list[str] = []
    portal_dir = repo_root / "portal"
    if not portal_dir.is_dir():
        return violations
    for html in sorted(portal_dir.rglob("*.html")):
        rel = html.relative_to(repo_root)
        for line_no, line in enumerate(html.read_text(encoding="utf-8").splitlines(), 1):
            if _CDN_SCRIPT_RE.search(line):
                violations.append(f"{rel}:{line_no}: external CDN <script> tag is forbidden")
            if _CDN_LINK_RE.search(line):
                violations.append(f"{rel}:{line_no}: external CDN <link> tag is forbidden")
    return violations


def find_supply_chain_violations(repo_root: Path) -> list[str]:
    """Run all supply-chain pinning and zero-CDN invariant checks."""
    violations: list[str] = []
    violations.extend(find_unpinned_github_actions(repo_root))
    violations.extend(find_unpinned_docker_images(repo_root))
    violations.extend(find_unpinned_node_deps(repo_root))
    violations.extend(find_unpinned_uvx_calls(repo_root))
    violations.extend(find_external_portal_cdn_assets(repo_root))
    return violations
