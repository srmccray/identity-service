---
id: '0021'
title: PostgreSQL Alembic Migration CI Gate and Revision Invariants
status: Complete
dependencies:
- TASK-0001
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0004
- ADR-0006
- ADR-0009
- ADR-0015
- ADR-0017
governing_prds:
- PRD-0004
governing_stories:
- US-0012
target_bc: core
---

# TASK-0021: PostgreSQL Alembic Migration CI Gate and Revision Invariants

## Summary
Add a live PostgreSQL 16 service container job to PR CI that executes `alembic upgrade head`, `alembic downgrade base`, and `alembic upgrade head` using the real `asyncpg` driver and `alembic/env.py` URL resolution (`DATABASE_URL_UNPOOLED` / `DATABASE_URL`). Pair this with fast offline pytest and Hypothesis property tests verifying every Alembic revision ID is `<= 32` characters (PostgreSQL `alembic_version.version_num` limit), there is strictly one migration head, and there are no orphan `down_revision` references.

## Definition of Done (Blackbox Frontdoor TDD)
1. PR CI includes a `postgres:16` service container job running `alembic upgrade head` -> `alembic downgrade base` -> `alembic upgrade head` cleanly via `asyncpg`.
2. Automated tests verify every revision in `alembic/versions/` satisfies `len(revision) <= 32`, forms a connected DAG with exactly one head, and resolves URLs identically for pooled/unpooled/SSL Neon-style inputs.
3. All tests pass offline (with PostgreSQL integration gated cleanly when `POSTGRES_TEST_URL`/`DATABASE_URL` is configured) and run unconditionally in CI (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Verify Alembic upgrade and downgrade round-trips on PostgreSQL 16 and enforce 32-char single-head revision invariants
  Given the Alembic migration scripts under "alembic/versions/"
  When PR CI executes "alembic upgrade head", "alembic downgrade base", and "alembic upgrade head" against a PostgreSQL 16 service container and runs migration invariant tests
  Then all migrations apply, revert, and re-apply cleanly on PostgreSQL
  And every revision ID is at most 32 characters with exactly one migration head
```

## Hypothesis Invariant Properties
- `prepare_async_database_url` round-trips Neon/Postgres query parameters (e.g., `sslmode`, `channel_binding`) idempotently without dropping credentials or host information, and revision-graph validator invariants reject any revision ID > 32 chars or multi-head branch.

## Mutation Testing Scope
- `src/core/database.py` URL normalization and any migration-invariant helper target >=80% mutant kill score under `mutmut`.
