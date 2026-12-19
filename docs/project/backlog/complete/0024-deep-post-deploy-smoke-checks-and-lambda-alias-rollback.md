---
id: '0024'
title: Deep Post-Deploy Smoke Checks and Lambda Alias Rollback
status: Complete
dependencies:
- TASK-0019
- TASK-0022
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0015
- ADR-0017
governing_prds:
- PRD-0004
governing_stories:
- US-0013
target_bc: infra
---

# TASK-0024: Deep Post-Deploy Smoke Checks and Lambda Alias Rollback

## Summary
Harden post-deploy verification and rollback safety:
1. Define a Lambda `live` alias in `infra/lib/identity-service-stack.ts` and point API Gateway's integration at the alias (preserving offline synth compatibility and least-privilege `lambda:UpdateAlias` / `lambda:GetAlias` grants for the deploy role).
2. Expand the post-deploy smoke check into a reusable script (`scripts/smoke_check.py`) validating `/healthz`, `/.well-known/jwks.json` (valid JSON with non-empty `keys`), `/.well-known/openid-configuration` (expected `issuer` and endpoints), and Portal `/` (HTTP `200` HTML shell).
3. Update `.github/workflows/deploy.yml` to capture the previous `live` alias version, publish and shift to the new version, run `scripts/smoke_check.py`, and automatically restore the `live` alias to the previous version while exiting non-zero if any check fails.

## Definition of Done (Blackbox Frontdoor TDD)
1. CDK stack synthesizes with a Lambda `live` alias, API Gateway integration referencing the alias, and least-privilege deploy role alias permissions verified via `aws-cdk-lib/assertions`.
2. `scripts/smoke_check.py` verifies `/healthz`, `/.well-known/jwks.json`, `/.well-known/openid-configuration`, and Portal `/` with retries/timeouts and clear JSON/text failure diagnostics.
3. `.github/workflows/deploy.yml` records the previous alias version, promotes on green smoke check, and rolls back automatically on failure before exiting non-zero.
4. Unit and BDD tests cover both green rollout and rollback paths (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Run deep multi-endpoint smoke checks and roll back the Lambda live alias automatically on failure
  Given a published Lambda version and a "live" alias configured in CDK and ".github/workflows/deploy.yml"
  When a deployment updates the candidate version and executes post-deploy smoke checks against "/healthz", "/.well-known/jwks.json", "/.well-known/openid-configuration", and "/"
  Then the "live" alias is promoted to the new version only when all endpoints succeed
  And if any smoke check fails, the workflow restores the "live" alias to the previous version and exits non-zero
```

## Hypothesis Invariant Properties
- `scripts/smoke_check.py` response validators reject malformed JSON, empty JWKS `keys`, mismatched `issuer`, non-200 status codes, and non-HTML Portal payloads across randomized inputs.

## Mutation Testing Scope
- `scripts/smoke_check.py` validator module targets >=80% mutant kill score under `mutmut`.
