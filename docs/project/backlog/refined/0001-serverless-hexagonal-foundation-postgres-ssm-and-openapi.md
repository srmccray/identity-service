---
id: '0001'
title: Serverless Hexagonal Foundation, Async Postgres, SSM Config, and Offline OpenAPI Export
status: Refined
created: 2026-12-17
dependencies: []
governing_adrs:
  - ADR-0002
  - ADR-0003
  - ADR-0007
  - ADR-0011
  - ADR-0015
governing_prds:
  - PRD-0001
governing_stories:
  - US-0006
target_bc: core
---

# TASK-0001: Serverless Hexagonal Foundation, Async Postgres, SSM Config, and Offline OpenAPI Export

## Summary
Establish the stateless Lambda/FastAPI hexagonal foundation in `src/core/`: typed configuration with optional AWS SSM Parameter Store cold-start loading (`/identity-service/<stage>/*`), async SQLAlchemy 2.0 (`asyncpg` + Lambda-safe `NullPool` / SQLite test parity) + Alembic migration harness, RFC 7807 Problem Details error middleware, `X-Request-ID` structured JSON logging, Mangum `lambda_handler.py` (`lifespan="off"`), and deterministic offline `openapi.json` export.

## Definition of Done (Blackbox Frontdoor TDD)
1. `create_app()` mounts `/healthz` (with optional DB readiness probe), RFC 7807 `application/problem+json` error formatting, and `X-Request-ID` propagation/emission.
2. Async SQLAlchemy 2.0 session/unit-of-work port supports `NullPool` for AWS Lambda and Alembic baseline migration execution.
3. Cold-start settings loader resolves environment variables first and falls back cleanly to configured SSM prefixes without leaking secret values into logs.
4. Deterministic offline OpenAPI exporter (`python -m core.openapi_export`) emits sorted `openapi.json` without requiring a running database.
5. Verified via blackbox frontdoor `pytest` + Hypothesis tests with all files `<500` lines.

## Acceptance Criteria

```gherkin
Scenario: Emit X-Request-ID and deterministic offline OpenAPI contract
  Given the FastAPI public frontdoor application
  When a client calls GET "/healthz" with or without an "X-Request-ID" header
  Then HTTP 200 is returned with a correlated "X-Request-ID" header
  And running offline OpenAPI export emits valid sorted JSON with zero database connection required
```

## Hypothesis Invariant Properties
- `@given(...)`: Arbitrary `X-Request-ID` correlation tokens and validation error payloads always serialize valid RFC 7807 Problem Details JSON without unhandled 500s or secret leakage.

## Mutation Testing Scope
- `src/core/` configuration, problem-details serializer, and request-id middleware (`>=80%` mutant kill target).
