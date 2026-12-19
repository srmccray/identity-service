---
id: '0013'
title: "Local Preflight Hooks and Post-Deploy Lambda Alias Rollback Safety"
status: Accepted
created: 2026-12-18
persona: "Devon"
target_bc: "infra"
feature: "FEAT-INFRA-04"
governing_prd: "PRD-0004"
scenarios:
  - "Install version-controlled pre-commit and pre-push hooks matching specops.toml preflight checks"
  - "Run deep multi-endpoint smoke checks and roll back the Lambda live alias automatically on failure"
---

# US-0013 — Local Preflight Hooks and Post-Deploy Lambda Alias Rollback Safety

## Governing PRD
- [`PRD-0004: Pre-Deploy Guardrails, Artifact & Migration Verification, and Release Hygiene`](../../product/shipped/prd-0004-pre-deploy-guardrails-and-release-reliability.md)

## User Story

**As** Devon (operating `auth.stephenmccray.com`),
**I want** reproducible local `pre-commit` and `pre-push` hooks aligned with CI plus deep multi-endpoint smoke checks backed by a Lambda `live` alias rollback mechanism,
**So that** defects are caught before pushing and any live regression automatically reverts traffic to the previous healthy version.

## Acceptance Criteria

```gherkin
Scenario: Install version-controlled pre-commit and pre-push hooks matching specops.toml preflight checks
  Given "scripts/install_hooks.sh" and "specops.toml"
  When a developer installs the repository hooks and triggers "pre-commit" or "pre-push"
  Then "pre-commit" runs ruff lint/format verification, shell syntax checks (and shellcheck when available), backlog isolation, lockfile check, anti-mock audit, secret scan, and SpecOps health
  And "pre-push" runs "uv lock --check", pytest, Node portal/infra tests, and conditional infra "tsc --noEmit" and "cdk synth" checks matching "specops.toml" preflight

Scenario: Run deep multi-endpoint smoke checks and roll back the Lambda live alias automatically on failure
  Given a published Lambda version and a "live" alias configured in CDK and ".github/workflows/deploy.yml"
  When a deployment updates the candidate version and executes post-deploy smoke checks against "/healthz", "/.well-known/jwks.json", "/.well-known/openid-configuration", and "/"
  Then the "live" alias is promoted to the new version only when all endpoints succeed
  And if any smoke check fails, the workflow restores the "live" alias to the previous version and exits non-zero
```
