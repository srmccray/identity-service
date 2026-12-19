---
id: '0018'
title: SSM Bootstrap Helper and Go-Live Runbook Documentation
status: Refined
dependencies:
- TASK-0015
- TASK-0017
governing_adrs:
- ADR-0001
- ADR-0002
- ADR-0003
- ADR-0010
- ADR-0015
governing_prds:
- PRD-0003
governing_stories:
- US-0011
target_bc: infra
---

# TASK-0018: SSM Bootstrap Helper and Go-Live Runbook Documentation

## Summary
Provide `scripts/bootstrap_ssm.py` to generate fresh Ed25519 signing keys + admin API key and safely preview (`--dry-run` default) or push (`--apply`) `/identity-service/prod/*` SSM `SecureString` parameters, and update `docs/how-to/infra/index.md` with the complete production go-live runbook for `https://auth.stephenmccray.com`.

## Definition of Done (Blackbox Frontdoor TDD)
1. `scripts/bootstrap_ssm.py --dry-run` outputs redacted secret summaries and valid Ed25519 key structure parseable by `Ed25519Keyring` without touching AWS.
2. `--apply` writes `SecureString` parameters via an injectable SSM port tested cleanly in `tests/test_bootstrap_ssm.py`.
3. `docs/how-to/infra/index.md` documents Neon/RDS Postgres, DNS/ACM options, OIDC bootstrap, SSM bootstrap, Google OAuth, and GitHub secrets/vars.

## Acceptance Criteria

```gherkin
Scenario: Gate CI/CD workflow on tests, SpecOps health, CDK deploy, and Alembic migrations before Lambda rollout
  Given ".github/workflows/deploy.yml" and "scripts/bootstrap_ssm.py"
  When CI/CD verification checks and dry-run SSM parameter generation execute
  Then deployment is gated on tests, lockfile check, OpenAPI export, optional CDK deploy, Alembic upgrade, and safe AWS secret checks while SSM bootstrap redacts all secrets by default
```

## Hypothesis Invariant Properties
- Verified via generated Ed25519 JWKS key compatibility and secret redaction tests in `tests/test_bootstrap_ssm.py`.

## Mutation Testing Scope
- `scripts/bootstrap_ssm.py` redaction and parameter payload construction (`tests/test_bootstrap_ssm.py`).
