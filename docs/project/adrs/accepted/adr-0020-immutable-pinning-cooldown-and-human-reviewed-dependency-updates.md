# ADR-0020: Immutable Pinning, Release-Age Cooldown, and Human-Reviewed Dependency Updates

## Status
Accepted

## Date
2026-12-19

## Context
Extends [ADR-0011](adr-0011-immutable-supply-chain-lockfile-enforcement.md) and amends the automated Dependabot PR clause of [ADR-0019](adr-0019-aws-preflight-path-scoped-deploys-and-autonomous-gates.md).

A package-management and dependency-security audit uncovered **7 concrete supply-chain gaps** that allow unreviewed or floating package versions to enter CI, local hooks, or container builds:

1. **Unpinned Node/CDK installs without a lockfile or script guard**: `infra/package.json` uses floating `^` ranges with no `infra/package-lock.json`, and CI/deploy/docs run `npm install --no-package-lock` without `--ignore-scripts` (allowing arbitrary `postinstall` execution and transitive drift).
2. **Unpinned `uvx` tool execution in CI and hooks**: `uvx ruff`, `uvx mypy`, and `uvx pip-audit` download and execute the latest PyPI releases on every run across `.github/workflows/ci.yml`, `scripts/hooks/pre-commit`, `scripts/hooks/pre-push`, and `specops.toml`.
3. **Mutable GitHub Actions tags and `version: "latest"`**: Workflows reference mutable tags (`@v7`, `@v4`, `@v6`, `@v10.4.2`) rather than immutable 40-char commit SHAs, and `astral-sh/setup-uv` passes `version: "latest"`.
4. **Mutable Docker tags and stripped wheel hashes**: `Dockerfile` (`public.ecr.aws/lambda/python:3.13`, `ghcr.io/astral-sh/uv:0.7`) and `.github/workflows/deploy.yml` (`postgres:16`, `aquasec/trivy:0.58.2`) omit `@sha256:` digests, and `Dockerfile` runs `uv export --no-hashes`, skipping SHA-256 wheel verification during container builds.
5. **Unbounded Python ranges, `--no-dev` audit blind spot, and no cooldown window**: `pyproject.toml` and `packages/identity-client/pyproject.toml` use unbounded `>=` ranges, `pip-audit` runs with `--no-dev` (skipping dev/test/CI packages), and no release-age cooldown protects against newly published compromised releases.
6. **Automated bot version-bump PRs**: `.github/dependabot.yml` opens weekly automated PRs (already opened PR #16 bumping `/infra` packages and PR #17 jumping `lambda/python` from `3.13` to `3.15`) rather than supporting periodic, human-reviewed upgrades.
7. **Missing pinning & zero-CDN automated invariants**: No CI invariant asserts 40-char SHA Action pins, `@sha256:` Docker digests, exact `infra/package.json` versions + lockfile presence, zero unpinned `uvx` calls, or zero external CDN `<script>`/`<link>` tags in `portal/`.

## Decision
We enforce **Immutable Pinning, Release-Age Cooldown, and Periodic Human-Reviewed Dependency Updates**:

1. **Exact Pinning & Lockfiles Everywhere**:
   - Pin exact versions in `infra/package.json` (no `^`/`~`), commit `infra/package-lock.json` (explicit human approval required per ADR-0011), add `infra/.npmrc` (`ignore-scripts=true`, `save-exact=true`, `package-lock=true`), switch CI/deploy/docs to `npm ci --ignore-scripts` + `npm audit --audit-level=high`, and verify lockfile sync in hooks and CI.
   - Move `ruff`, `mypy`, and `pip-audit` into `[dependency-groups] dev` in `pyproject.toml` so they are hash-locked in `uv.lock` and invoked via `uv run` (zero unpinned `uvx`). Tighten root app `pyproject.toml` pins and scan both runtime and dev dependencies with `pip-audit`.
2. **Immutable CI Actions & Container Digests**:
   - Pin all GitHub Actions `uses:` references to 40-char commit SHAs with trailing version comments, and pin `astral-sh/setup-uv` `version:` to an exact semver (zero `"latest"`).
   - Pin all `Dockerfile` and workflow container images to `@sha256:` digests and remove `--no-hashes` from `Dockerfile` so `uv pip install --require-hashes` validates every wheel cryptographically.
3. **Periodic Human-Reviewed Updates with `>= 7 Day` Cooldown**:
   - Set `open-pull-requests-limit: 0` in `.github/dependabot.yml` to disable automated version-bump PRs while keeping passive GitHub Security Alerts active.
   - Introduce a read-only scheduled monthly/on-demand `dependency-audit.yml` workflow, `scripts/dependency_audit.py`, and Diataxis runbook recommending upgrades using a `>= 7 day` release-age cooldown (`uv lock --exclude-newer` and npm maturity cutoffs), with explicit human diff review before modifying any lockfile (ADR-0011).
4. **Automated Supply-Chain Pinning Invariants**:
   - Enforce SHA-pinned Actions, digest-pinned Docker images, exact `infra/package.json` versions + `infra/package-lock.json` + `infra/.npmrc` (`ignore-scripts=true`), zero unpinned `uvx` calls, and zero external CDN scripts in `portal/` via `scripts/ci_invariants.py --supply-chain`.

## Consequences
- **Positive**: Closes floating-version, `postinstall`, tag-mutation, wheel-tampering, and fresh-release supply-chain attack vectors; eliminates noisy unvetted bot PRs while preserving passive security alerts and structured periodic human review.
- **Negative**: Requires explicit human approval to regenerate `uv.lock` and commit `infra/package-lock.json` during Milestone 3c, plus periodic scheduled maintenance (~monthly) to refresh pins and digests cleanly.
