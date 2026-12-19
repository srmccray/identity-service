---
id: '0019'
title: Lambda Container Build and Handler Import Smoke Gate
status: Complete
dependencies:
- TASK-0017
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0004
- ADR-0006
- ADR-0011
- ADR-0015
- ADR-0017
governing_prds:
- PRD-0004
governing_stories:
- US-0012
target_bc: infra
---

# TASK-0019: Lambda Container Build and Handler Import Smoke Gate

## Summary
Upgrade pull request CI in `.github/workflows/deploy.yml` so `test-and-verify` executes the real ARM64 Lambda packaging build (`scripts/package_lambda.sh`) inside `public.ecr.aws/lambda/python:3.13` instead of stopping at `--check`. Run an in-container smoke invocation of `lambda_handler.handler` against `GET /healthz` and `GET /.well-known/openid-configuration` (or offline import + handler check) and enforce an explicit compressed `lambda.zip` size budget so missing container binaries, bind-mount cleanup failures, or stripped dependency breaks fail before merge.

## Definition of Done (Blackbox Frontdoor TDD)
1. `.github/workflows/deploy.yml` builds `lambda.zip` inside `public.ecr.aws/lambda/python:3.13` during pull request verification (and reuses or rebuilds cleanly on `main` deploy).
2. An in-container smoke invocation verifies `lambda_handler.handler` returns HTTP `200` for `GET /healthz` with the packaged bundle and zero host venv leakage.
3. A zip size budget check fails CI if `lambda.zip` exceeds the configured threshold (e.g., 50 MB compressed / 200 MB uncompressed).
4. `tests/test_infra_stack.py` and `pytest-bdd` scenarios for `US-0012` verify the workflow contract and pass cleanly (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Build ARM64 Lambda package in the official runtime container, smoke-invoke lambda_handler.handler, and enforce zip size budget on pull requests
  Given a pull request targeting "main" and "scripts/package_lambda.sh"
  When the PR verification job in ".github/workflows/deploy.yml" builds the bundle inside "public.ecr.aws/lambda/python:3.13"
  Then packaging completes without missing container binaries or bind-mount cleanup errors
  And an in-container smoke invocation of "lambda_handler.handler" for "GET /healthz" returns status 200
  And the resulting archive stays within the configured compressed size budget
```

## Hypothesis Invariant Properties
- Existing packaging filter invariants in `tests/test_infra_stack.py` extended with deterministic archive-size threshold validation across boundary values.

## Mutation Testing Scope
- Workflow and shell packaging logic verified via blackbox container/script tests (`tests/test_infra_stack.py`, `pytest-bdd` for `US-0012`); shell/YAML excluded from Python `mutmut` scope.
