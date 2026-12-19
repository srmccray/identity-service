---
id: '0051'
title: Scheduled Production Synthetic Canary Workflow
status: Complete
dependencies:
- TASK-0044
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0017
- ADR-0019
governing_prds:
- PRD-0006
governing_stories:
- US-0020
target_bc: infra
---

# TASK-0051: Scheduled Production Synthetic Canary Workflow

## Summary
Add `.github/workflows/canary.yml` running on a recurring cron schedule (e.g., every 6 hours) and manual `workflow_dispatch` to invoke `scripts/smoke_check.py --base-url "https://auth.stephenmccray.com"` (including `/healthz?check_db=true`, `/.well-known/jwks.json`, `/.well-known/openid-configuration`, and Portal `/`). Catches silent external breakage (expired TLS certs, Neon Postgres downtime, SSM drift, or CloudFront routing regressions) between deployments.

## Definition of Done (Blackbox Frontdoor TDD)
1. `.github/workflows/canary.yml` uses Node 24-compatible actions, runs on a cron schedule and `workflow_dispatch`, and enforces `timeout-minutes: 5`.
2. Executes `uv run python scripts/smoke_check.py --base-url "https://auth.stephenmccray.com" --retries 3 --retry-delay 5`.
3. Workflow contract tests verify schedule, permissions (`contents: read`), and smoke check command.

## Acceptance Criteria

```gherkin
Scenario: Monitor live production endpoints continuously via a scheduled synthetic canary workflow
  Given ".github/workflows/canary.yml"
  When the scheduled cron or manual workflow_dispatch runs
  Then it invokes "scripts/smoke_check.py" against "https://auth.stephenmccray.com" verifying "/healthz?check_db=true", JWKS, OIDC discovery, and Portal "/"
```

## Hypothesis Invariant Properties
- Covered by `scripts/smoke_check.py` property invariants in `TASK-0044`.

## Mutation Testing Scope
- YAML workflow verified via Python contract tests; excluded from `mutmut`.
