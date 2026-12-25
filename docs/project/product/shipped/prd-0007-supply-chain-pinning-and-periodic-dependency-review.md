---
id: '0007'
title: Supply-Chain Pinning, Lockfile Hardening & Periodic Dependency Review
status: Shipped
shipped_date: 2026-12-19
created: 2026-12-19
target_persona: Sam, Devon
component: infra
---

# PRD-0007 — Supply-Chain Pinning, Lockfile Hardening & Periodic Dependency Review

## Who this is for

- **Sam (Supply-Chain & Dependency Security Steward)**: Wants every Python, Node/CDK, Docker, and GitHub Actions dependency cryptographically locked with zero floating `latest`/`^`/`>=` installs, automated bot version-bump PRs turned off, and a disciplined periodic human-reviewed upgrade workflow with a release-age cooldown window.
- **Devon (Serverless Platform & Security Operator)**: Wants CI, local git hooks, and Lambda container builds to be reproducible and tamper-evident so compromised upstream releases cannot sneak into `auth.stephenmccray.com`.

## What the person cannot do today

- `infra/package.json` uses floating `^` ranges with no `infra/package-lock.json`, and CI/deploy/docs run `npm install --no-package-lock` without `--ignore-scripts`.
- `ruff`, `mypy`, and `pip-audit` run via unpinned `uvx` calls that pull the latest PyPI release on every CI and local hook run.
- GitHub Actions workflows reference mutable version tags (`@v7`, `@v4`, `@v6`, `@v10.4.2`) and `astral-sh/setup-uv` uses `version: "latest"`.
- `Dockerfile` and `deploy.yml` reference mutable Docker tags (`lambda/python:3.13`, `uv:0.7`, `postgres:16`, `trivy:0.58.2`) without `@sha256:` digests, and `Dockerfile` strips wheel hashes with `--no-hashes`.
- `pyproject.toml` uses unbounded `>=` ranges, `pip-audit` uses `--no-dev` (skipping dev/test/CI packages), and no `>= 7 day` release-age cooldown is enforced before accepting updates.
- `.github/dependabot.yml` opens automatic weekly PRs (already opening PR #16 for `/infra` and PR #17 bumping `lambda/python` from `3.13` to `3.15`) instead of leaving updates to periodic human review.
- No automated CI invariant catches tag/range/digest regressions, unpinned `uvx` commands, or external CDN `<script>`/`<link>` tags in `portal/`.

## What good looks like

### P0 — Lock All Python & Node/CDK Dependencies (`US-0021`)
1. **Node/CDK Exact Pinning, Lockfile, `npm ci --ignore-scripts` & `npm audit`**: Pin exact versions in `infra/package.json`, commit `infra/package-lock.json` (with explicit human approval per ADR-0011), add `infra/.npmrc` (`ignore-scripts=true`, `save-exact=true`, `package-lock=true`), switch all workflows/hooks/docs to `npm ci --ignore-scripts`, add `npm audit --audit-level=high` in `ci.yml`, and enforce lockfile sync in hooks.
2. **Python Exact Pinning, Locked Dev/CI Tools & Full `pip-audit`**: Add `ruff`, `mypy`, and `pip-audit` into `[dependency-groups] dev` in `pyproject.toml`, tighten root app pins (and bounded major upper-bounds in `packages/identity-client/pyproject.toml`), regenerate `uv.lock` (explicit human approval per ADR-0011), replace all unpinned `uvx` calls with `uv run`, and expand `pip-audit` to scan both runtime and dev dependencies.

### P1 — Immutable Actions, Container Digests & Pinning Invariants (`US-0022`)
3. **SHA-Pinned GitHub Actions & Exact `setup-uv` Version**: Pin every `uses:` reference in `.github/workflows/*.yml` to a 40-char commit SHA with a version comment and replace every `version: "latest"` in `astral-sh/setup-uv` with an exact semver.
4. **Digest-Pinned Docker Images & Verified Wheel Hashes**: Pin all `Dockerfile` and workflow container images to `@sha256:` digests and remove `--no-hashes` from `Dockerfile` so `uv pip install --require-hashes` validates wheel hashes during image builds.
5. **Automated Supply-Chain Pinning & Zero-CDN Invariants**: Enforce SHA-pinned Actions, digest-pinned Docker images, exact `infra/package.json` versions + `infra/package-lock.json` + `infra/.npmrc`, zero unpinned `uvx` calls, and zero external CDN scripts in `portal/` via `scripts/ci_invariants.py`.

### P2 — Periodic Human-Reviewed Dependency Audit & Governance (`US-0023`)
6. **Disable Auto-PR Dependabot & Add Periodic Audit Workflow**: Set `open-pull-requests-limit: 0` across all ecosystems in `.github/dependabot.yml` (keeping passive security alerts), add read-only `scripts/dependency_audit.py` computing the `>= 7 day` release-age cooldown cutoff, and add `.github/workflows/dependency-audit.yml` (monthly cron + `workflow_dispatch`).
7. **Dependency Review Runbook, `AGENTS.md` Policy & Milestone 3c BDD Capstone**: Publish Diataxis guide `docs/how-to/infra/dependency-review.md`, codify locked-version / periodic human-reviewed updates in `AGENTS.md`, and verify `US-0021`–`US-0023` via `tests/milestone3c.feature` and `tests/test_bdd_milestone3c.py`.

## What this does not do

- Does not automatically merge or open version-bump dependency PRs.
- Does not bypass ADR-0011 human approval before modifying `uv.lock` or `infra/package-lock.json`.
- Does not upgrade runtime Python beyond `3.13` (e.g., rejects unvetted bot jumps to `3.15`).
- Does not alter end-user OIDC, authentication, or portal runtime behavior.

## Checkable Outcomes

1. `infra/package.json` contains zero `^`/`~`/`*` ranges, `infra/package-lock.json` is committed, `infra/.npmrc` enforces `ignore-scripts=true`, and CI runs `npm ci --ignore-scripts` and `npm audit --audit-level=high`.
2. `ruff`, `mypy`, and `pip-audit` are locked in `uv.lock`, zero unpinned `uvx` calls remain in workflows/hooks/`specops.toml`, root app Python deps use exact pins, and `pip-audit` audits both runtime and dev dependencies.
3. Every `uses:` entry in `.github/workflows/*.yml` is pinned to a 40-char commit SHA and zero `version: "latest"` entries remain.
4. Every Docker image in `Dockerfile` and `.github/workflows/*.yml` includes an immutable `@sha256:` digest, and `Dockerfile` installs Python wheels with `--require-hashes`.
5. `scripts/ci_invariants.py --supply-chain` passes and rejects floating tags/ranges/unpinned `uvx`/external CDN scripts in property tests.
6. `.github/dependabot.yml` sets `open-pull-requests-limit: 0` on every ecosystem, and `.github/workflows/dependency-audit.yml` runs read-only with `scripts/dependency_audit.py` reporting outdated/vulnerable packages and a `>= 7 day` cooldown cutoff.
7. `docs/how-to/infra/dependency-review.md`, `AGENTS.md`, and `tests/test_bdd_milestone3c.py` pass cleanly.

## Implementing Backlog Tasks

- `TASK-0056`, `TASK-0057`, `TASK-0058`, `TASK-0059`
- [`TASK-0087`: Adopt tagged first-party releases and auto-merged pin bumps](../../backlog/complete/0087-adopt-tagged-first-party-releases-and-auto-merged-p.md)
- [`TASK-0088`: Document release-driving commit messages and automated pin bumps for agents](../../backlog/complete/0088-document-release-driving-commit-messages-and-automa.md)
- [`TASK-0089`: Run pr-aws-preflight on every PR and keep auto-merge pin PRs up to date](../../backlog/complete/0089-run-pr-aws-preflight-on-every-pr-and-keep-auto-merg.md)
