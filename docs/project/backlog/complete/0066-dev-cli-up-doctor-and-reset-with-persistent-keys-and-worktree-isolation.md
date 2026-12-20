---
id: '0066'
title: Dev CLI Up, Doctor and Reset with Persistent Keys and Worktree Isolation
status: Complete
dependencies:
- TASK-0065
- TASK-0072
governing_adrs:
- ADR-0003
- ADR-0006
- ADR-0007
- ADR-0009
- ADR-0012
- ADR-0022
governing_prds:
- PRD-0009
governing_stories:
- US-0026
target_bc: devkit
---

# TASK-0066: Dev CLI Up, Doctor and Reset with Persistent Keys and Worktree Isolation

## Summary
Add `scripts/dev.py` (`up`, `doctor`, `reset`) backed by `src/devkit`: defaulting to `--db postgres` (100% local PostgreSQL 16 per-worktree database via `TASK-0072`, with `--db sqlite` opt-in), gitignored `.local/` state, persisted dev Ed25519 keyring, runtime-generated admin key, local issuer `http://localhost:<port>`, free HTTP port selection, `alembic upgrade head`, uvicorn `--reload`, `--json` output, and stable exit codes. `dev.py reset` drops/recreates the worktree's isolated database (and optionally rotates keys with `--all`). Add `.local/` to `.gitignore`.

## Definition of Done (Blackbox Frontdoor TDD)
1. `dev.py up` defaults to local PostgreSQL 16, runs migrations, and serves `/healthz?check_db=true` 200 with zero external network calls.
2. A token survives a reload and still verifies.
3. Two worktrees run `up` concurrently on different HTTP ports and isolated per-worktree databases.
4. `doctor --json` reports issuer, port, DB, kid, and health.
5. `uv run spec-ops health`, `uv run pytest`, and `uv lock --check` pass; every file stays below 400 lines.

## Acceptance Criteria

```gherkin
Scenario: Restarting keeps tokens valid
  Given a sandbox started with dev.py up and an issued token
  When the sandbox reloads
  Then the token still verifies against local JWKS
```

## Hypothesis Invariant Properties
- Port selection never returns an in-use or duplicate port; keyring persistence round-trips (write -> load == same kids).

## Mutation Testing Scope
- `src/devkit/keys.py` and `src/devkit/ports.py` (>= 80% mutant kill).
