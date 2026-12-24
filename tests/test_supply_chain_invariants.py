"""Blackbox and Hypothesis property tests for supply-chain pinning invariants (TASK-0057)."""

from __future__ import annotations

import json
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st
from platform_ci.core import PlatformCiConfig, SupplyChainConfig
from platform_ci.supply_chain import (
    find_external_cdn_assets,
    find_unpinned_docker_images,
    find_unpinned_github_actions,
    find_unpinned_node_deps,
    find_unpinned_uvx_calls,
    is_digest_pinned_image,
    is_exact_npm_version,
    is_sha_pinned_action,
    run_supply_chain_checks,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
_SYNTH_SHA = "a" * 40
_SYNTH_DIGEST = "sha256:" + ("0" * 64)


def test_repo_passes_all_supply_chain_invariants() -> None:
    cfg = PlatformCiConfig.from_pyproject(REPO_ROOT).supply_chain
    report = run_supply_chain_checks(REPO_ROOT, cfg)
    assert report.passed is True
    assert report.findings == ()


@given(st.sampled_from(["v1", "v7", "v10.4.2", "main", "master", "latest"]))
def test_property_floating_action_refs_rejected(ref: str) -> None:
    assert is_sha_pinned_action(f"actions/checkout@{ref}") is False


@given(st.text(alphabet="0123456789abcdef", min_size=40, max_size=40))
def test_property_40_hex_action_shas_accepted(sha: str) -> None:
    assert is_sha_pinned_action(f"actions/checkout@{sha}") is True


@given(st.text(alphabet="0123456789abcdef", min_size=64, max_size=64))
def test_property_sha256_docker_digests_accepted(hex_digest: str) -> None:
    assert is_digest_pinned_image(f"postgres:16@sha256:{hex_digest}") is True


@given(st.sampled_from(["postgres:16", "ubuntu:latest", "alpine", "ghcr.io/foo/bar:0.7"]))
def test_property_mutable_docker_tags_rejected(image_ref: str) -> None:
    assert is_digest_pinned_image(image_ref) is False


@given(st.sampled_from(["^2.1.0", "~1.4.0", ">=3.0.0", "*", "latest", ""]))
def test_property_floating_npm_specs_rejected(spec: str) -> None:
    assert is_exact_npm_version(spec) is False


@given(
    st.integers(min_value=0, max_value=99),
    st.integers(min_value=0, max_value=99),
    st.integers(min_value=0, max_value=99),
)
def test_property_exact_npm_semver_accepted(major: int, minor: int, patch: int) -> None:
    assert is_exact_npm_version(f"{major}.{minor}.{patch}") is True


def test_detects_synthetic_violations_in_temp_repo(tmp_path: Path) -> None:
    wf = tmp_path / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "ci.yml").write_text(
        f"steps:\n  - uses: actions/checkout@v7\n  - uses: astral-sh/setup-uv@{_SYNTH_SHA}\n"
        f"    with:\n      version: \"latest\"\n  - run: uvx ruff check .\n"
        f"  - image: postgres:16\n  - aquasec/trivy:0.58.2 image .\n",
        encoding="utf-8",
    )
    (tmp_path / "Dockerfile").write_text(
        f"FROM public.ecr.aws/lambda/python:3.13 AS builder\n"
        f"COPY --from=ghcr.io/astral-sh/uv:0.9.26 /uv /bin/uv\n"
        f"RUN uv export --no-hashes -o req.txt && uv pip install -r req.txt\n"
        f"FROM public.ecr.aws/lambda/python:3.13@{_SYNTH_DIGEST}\n"
        f"COPY --from=builder /opt /opt\n",
        encoding="utf-8",
    )
    infra = tmp_path / "infra"
    infra.mkdir()
    (infra / "package.json").write_text(
        json.dumps({"dependencies": {"aws-cdk-lib": "^2.170.0"}, "devDependencies": {}}),
        encoding="utf-8",
    )
    portal = tmp_path / "portal"
    portal.mkdir()
    (portal / "index.html").write_text(
        '<script src="https://cdn.example.com/lib.js"></script>\n'
        '<link rel="stylesheet" href="https://cdn.example.com/a.css" />\n',
        encoding="utf-8",
    )

    sc_cfg = SupplyChainConfig(node_dirs=("infra",), cdn_html_globs=("portal/**/*.html",))
    assert len(find_unpinned_github_actions(tmp_path)) == 2
    assert len(find_unpinned_docker_images(tmp_path)) == 6
    assert len(find_unpinned_node_deps(tmp_path, sc_cfg)) == 3
    assert len(find_unpinned_uvx_calls(tmp_path)) == 1
    assert len(find_external_cdn_assets(tmp_path, sc_cfg)) == 2
