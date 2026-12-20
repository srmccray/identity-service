---
id: '0065'
title: Environment Profile and Production Safety Guard
status: Complete
dependencies: []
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
- US-0030
target_bc: core
---

# TASK-0065: Environment Profile and Production Safety Guard

## Summary
Add `Settings.app_env` (`local|test|staging|production`, default `local`) and the pure policy module `src/devkit/guard.py` that derives which developer features are enabled. Set `ENV APP_ENV=production` in `Dockerfile` (so the Lambda container image defaults to `production` with zero CloudFormation replacements; CDK `APP_ENV` wiring can be added separately if desired per AGENTS.md invariant #4) and pass `app_env="production"` in `src/composition/openapi_export.py` (`build_offline_app`). Make composition fail closed and refuse to start for `app_env="local"` when `AWS_LAMBDA_FUNCTION_NAME`, `AWS_EXECUTION_ENV`, or a non-empty `ssm_parameter_prefix` is set, and mount a `/_dev` router stub only when `app_env == "local"`. Register the `devkit` component dependency rule (only `composition` may import it).

## Definition of Done (Blackbox Frontdoor TDD)
1. `/_dev/*` returns 404 and is absent from OpenAPI for `app_env="production"` and `build_offline_app()`; `Dockerfile` sets `ENV APP_ENV=production`.
2. `app_env="local"` with `AWS_LAMBDA_FUNCTION_NAME`, `AWS_EXECUTION_ENV`, or non-empty `ssm_parameter_prefix` fails startup with a clear error.
3. `uv run spec-ops health --architecture` shows only `composition` depends on `devkit`.
4. `uv run spec-ops health`, `uv run pytest`, and `uv lock --check` pass; every file stays below 400 lines.

## Acceptance Criteria

```gherkin
Scenario: Dev routes are absent in production and offline OpenAPI export
  Given the app created with app_env "production" or via build_offline_app()
  When "/_dev/mailbox" is requested or OpenAPI is exported
  Then the response is 404 and OpenAPI lists no dev routes
```

## Hypothesis Invariant Properties
- For all generated settings with `app_env != local`, the feature policy disables every dev feature; local+Lambda is always rejected.

## Mutation Testing Scope
- `src/devkit/guard.py` (>= 80% mutant kill).
