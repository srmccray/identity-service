---
title: "Periodic Human-Reviewed Dependency Updates & Supply-Chain Runbook"
bounded_context: "infra"
quadrant: "how-to"
status: "Accepted"
governing_prd: "PRD-0007"
governing_story: "US-0021, US-0022, US-0023"
---

# Periodic Human-Reviewed Dependency Updates (`ADR-0020`)

This repository enforces **immutable pinning and human-reviewed dependency upgrades** across Python, Node/CDK, Docker, and GitHub Actions. Automated version-bump PRs are intentionally disabled (`open-pull-requests-limit: 0` in `.github/dependabot.yml`) while passive GitHub Security Alerts remain enabled.

## Why No Floating Versions or Auto-Bump Bots?

- **Floating ranges (`^`, `~`, `>=`, `latest`) and unpinned `uvx` calls** silently pull compromised upstream releases into CI, hooks, or container builds before maintainers can react.
- **Automated bot PRs** introduce review noise and propose unvetted jumps (such as bumping Lambda runtime Python from `3.13` to `3.15`) without respecting a release-age cooldown window.
- **Release-age cooldown (`>= 7 days`)** gives registries, scanners, and the community time to catch and yank malicious fresh releases before our locks move.

## Monthly Review Checklist

`.github/workflows/dependency-audit.yml` runs on the **1st of every month** (and on manual `workflow_dispatch`) with read-only `permissions: { contents: read }`. It runs pinning invariants, full runtime+dev `pip-audit`, `npm audit --audit-level=high`, and prints the current `>= 7 day` cooldown cutoff.

1. **Generate the current review report and cutoff date locally:**

```bash
uv run python scripts/dependency_audit.py --cooldown-days 7 --run-audits
```

2. **Refresh Python dependencies (with explicit human approval per `ADR-0011`):**

```bash
# Replace <cutoff> with the UTC timestamp printed by scripts/dependency_audit.py
uv lock --upgrade --exclude-newer <cutoff>
uv sync --locked
uv export --frozen --no-editable --no-emit-workspace --no-hashes -o /tmp/audit-reqs.txt \
  && uv run pip-audit -r /tmp/audit-reqs.txt --no-deps --disable-pip \
  && rm -f /tmp/audit-reqs.txt
```

Update exact pins in `pyproject.toml` (including `[dependency-groups] dev` tools `ruff`, `mypy`, `pip-audit`), and inspect `git diff uv.lock` carefully for unexpected new transitive packages or source URLs.

3. **Refresh Node/CDK dependencies (`infra/`):**

```bash
cd infra
npm ci --ignore-scripts
npm audit --audit-level=high
# When intentionally updating a specific package:
# npm install --save-exact --ignore-scripts <pkg>@<version>
npm test
npx cdk synth --quiet
```

Inspect `git diff infra/package.json infra/package-lock.json` and confirm `infra/.npmrc` keeps `ignore-scripts=true`, `save-exact=true`, and `package-lock=true`.

4. **Refresh GitHub Actions commit SHAs & Docker `@sha256:` digests:**

- Resolve the full 40-char commit SHA for any Action tag being bumped and update both the SHA and trailing `# vX.Y.Z` comment across `.github/workflows/*.yml`.
- Keep `astral-sh/setup-uv` `version:` pinned to an exact semver matching `Dockerfile`.
- Inspect multi-arch digests via `docker buildx imagetools inspect <image>:<tag>` and update `Dockerfile` and `.github/workflows/deploy.yml` (`postgres`, `trivy`) digests together. Never re-add `--no-hashes` in `Dockerfile`.

5. **Run full verification before opening a standalone dependency-bump PR:**

```bash
uv run python scripts/ci_invariants.py --file-limits --numbering --registries --links --supply-chain
uv run ruff check src tests scripts packages alembic examples
uv run mypy src packages/identity-client/src scripts
uv run pytest
node --test portal/tests/*.test.mjs infra/tests/stack.test.mjs
```

## Emergency CVE Exception Process

When a `HIGH` or `CRITICAL` advisory affects a pinned package and the fixed version is newer than 7 days:

1. Generate the exception report with `uv run python scripts/dependency_audit.py --cooldown-days 0 --allow-emergency-cve`.
2. Upgrade **only** the affected package (and minimum required transitives) in a standalone PR with the advisory ID (`CVE-...` / `GHSA-...`) in the commit message.
3. Verify `pip-audit`, `npm audit --audit-level=high`, Trivy container scan, and full CI pass cleanly before merging.

## Specifications & Traceability
- **Governing PRD**: [PRD-0007](../../project/product/accepted/prd-0007-supply-chain-pinning-and-periodic-dependency-review.md)
- **Governing ADRs**: [ADR-0011](../../project/adrs/accepted/adr-0011-immutable-supply-chain-lockfile-enforcement.md), [ADR-0020](../../project/adrs/accepted/adr-0020-immutable-pinning-cooldown-and-human-reviewed-dependency-updates.md)
- **User Stories**: [US-0021](../../project/user_stories/accepted/us-0021-locked-python-and-node-dependencies-with-zero-floating-installs.md), [US-0022](../../project/user_stories/accepted/us-0022-immutable-github-actions-shas-and-docker-digest-pinning.md), [US-0023](../../project/user_stories/accepted/us-0023-periodic-human-reviewed-dependency-audit-and-cooldown-governance.md)
