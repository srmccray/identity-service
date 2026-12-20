---
id: '0072'
title: Local Postgres 16 Compose Profile and Per-Worktree Database Resolver
status: Complete
dependencies:
- TASK-0065
governing_adrs:
- ADR-0003
- ADR-0006
- ADR-0007
- ADR-0009
- ADR-0020
- ADR-0022
governing_prds:
- PRD-0009
governing_stories:
- US-0026
target_bc: devkit
---

# TASK-0072: Local Postgres 16 Compose Profile and Per-Worktree Database Resolver

## Summary
Add digest-pinned (`postgres:16@sha256:ecbbbb0453093dc78b6b392958709fe7a7c631c1e860f0123ef4938c2c5246ea`) `compose.dev.yml` bound to `127.0.0.1:54329` (configurable via `DEV_PG_PORT`), and `src/devkit/database.py` defaulting `--db` to `"postgres"` (100% local, zero external network dependency). Ensure `src/devkit/database.py` starts/verifies local Postgres readiness (raising a clear actionable error if the Docker daemon is stopped), provisions and drops isolated per-worktree databases (`identity_dev_<worktree_slug>`) over `asyncpg`, supports `--db sqlite` fallback and explicit `DATABASE_URL` overrides, and extends `scripts/supply_chain_invariants.py` (`find_unpinned_docker_images`) to enforce `@sha256:` image digests in `compose*.yml` / `docker-compose*.yml`.

## Definition of Done (Blackbox Frontdoor TDD)
1. Default `--db postgres` provisions `identity_dev_<worktree_slug>` on local PostgreSQL 16, runs migrations, and passes `/healthz?check_db=true` with zero cloud dependency; `--db sqlite` remains available as a daemon-free fallback.
2. `uv run python scripts/ci_invariants.py --supply-chain` verifies `@sha256:` pinning in `compose.dev.yml`.
3. `uv run spec-ops health`, `uv run pytest`, and `uv lock --check` pass; every file stays below 400 lines.

## Acceptance Criteria

```gherkin
Scenario: Local Postgres 16 parity and per-worktree isolation
  Given the digest-pinned compose.dev.yml Postgres 16 profile
  When dev.py up runs with the default --db postgres in two worktrees
  Then each worktree provisions an isolated local database, applies migrations, and passes /healthz?check_db=true
```

## Hypothesis Invariant Properties
- Database URL selection is a pure function of flags and environment.

## Mutation Testing Scope
- `src/devkit/database.py` (>= 80% mutant kill).
