---
id: '0044'
title: DB and SSM-Aware Smoke Checks and Cold-Start Resilience
status: Complete
dependencies:
- TASK-0024
- TASK-0034
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0015
- ADR-0017
- ADR-0019
governing_prds:
- PRD-0006
governing_stories:
- US-0018
target_bc: infra
---

# TASK-0044: DB & SSM-Aware Smoke Checks and Cold-Start Resilience

## Summary
Upgrade `scripts/smoke_check.py` to check `/healthz?check_db=true` (validating live SSM parameter loading, IAM permissions, and PostgreSQL connectivity in addition to `/.well-known/jwks.json`, `/.well-known/openid-configuration`, and Portal `/`). Increase default cold-start timeout/retry tolerance so container Lambda cold starts never trigger false-positive rollback failures while genuine DB/SSM errors still fail fast and roll back `live`.

## Definition of Done (Blackbox Frontdoor TDD)
1. `scripts/smoke_check.py` probes `/healthz?check_db=true` and asserts HTTP `200` with `{"db": "ok"}` semantics alongside JWKS, OIDC discovery, and Portal `/`.
2. Default per-request timeout and retry settings handle container Lambda cold starts cleanly.
3. Unit, Hypothesis, and BDD tests verify healthy, DB-unavailable (`503`), and timeout scenarios (`<400` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Verify DB and SSM readiness via /healthz?check_db=true with cold-start resilient retries before confirming Lambda live alias
  Given "scripts/smoke_check.py" running against a target base URL
  When smoke checks execute after a Lambda container release
  Then "/healthz?check_db=true", "/.well-known/jwks.json", "/.well-known/openid-configuration", and "/" are all verified
  And a non-200 or DB-unhealthy response fails the check so the workflow rolls back the "live" alias automatically
```

## Hypothesis Invariant Properties
- Any non-200 status or missing `db == "ok"` payload on `/healthz?check_db=true` deterministically marks the smoke run as failed regardless of other endpoints passing.

## Mutation Testing Scope
- Target response-validation helpers in `scripts/smoke_check.py` for >=80% mutant kill score under `mutmut`.
