---
id: '0078'
title: "Cut infra over to SHA-pinned platform-cdk with zero replacements"
status: Complete
prs:
  - 48
created: 2026-12-24
target_bc: infra
governing_adrs:
  - ADR-0018
  - ADR-0019
  - ADR-0024
governing_prds:
  - PRD-0011
governing_stories:
  - US-0034
---

# TASK-0078: Cut infra over to SHA-pinned platform-cdk with zero replacements

## Summary
This is platform-cdk TASK-0015. Replace the hand-written CDK constructs in `infra/lib/` with `@srmccray/platform-cdk` v0.1.0 (`3884a30dc09cfa2dc8f21c56947c4fb09e1250a1`, ADR-0024), following platform-cdk's `docs/how-to/migrate-existing-service.md`. identity already runs `ApiMonitoring`, so this single PR is the whole cutover.

1. **Pin:** `npm --prefix infra pkg set "dependencies.@srmccray/platform-cdk=git+https://github.com/srmccray/platform-cdk.git#3884a30dc09cfa2dc8f21c56947c4fb09e1250a1"`, then `npm --prefix infra install --ignore-scripts`.
2. **Swap:** `lib/identity-service-stack.ts` composes:
   - `createSiteBucket({ id: "PortalBucket", enforceSSL: false })`
   - `createApiRepository({ lambdaFunctionNamePattern: "*" })`
   - `createContainerFunction`:
     - `asset` source with `dockerAssetExcludes("portal", "portal/**")`
     - `retention` logging, `ONE_MONTH`
     - `functionName: identity-service-api-img[-stage]`, SSM `GetParametersByPath`/`GetParameters`, SES grant, optional reserved concurrency and `SES_SOURCE_EMAIL`
   - `createEdgeRouting`:
     - `default-integration` routes and the `execute-api` origin
     - `ids` `Distribution`/`LambdaIntegration`/`PortalOAC`
     - `AUTH_ROUTE_THROTTLES` and a default 100/200 throttle
     - the `/.well-known/*` `JwksEdgeCachePolicy` and identity's uncached paths
   - Inline `createGitHubDeployRole`/`createGitHubPreflightRole` with `legacyWildcardScopes: true`
   - `ApiMonitoring` id `Monitoring` with `enforceSSL: false`
   - `emitStandardOutputs` with the legacy keys and extras `deploy.yml` reads

   The class, props and public fields are unchanged. Delete `lib/{deploy-role,domain,edge-routing,monitoring}.ts`.
3. **Tests:**
   - `tests/cdk-template.test.ts` keeps its template assertions unchanged, and adds checks for no CORS preflight and for every `deploy.yml` output key.
   - `tests/stack.test.mjs` asserts repository wiring (the exact pin, and that `infra/lib` holds only the stack) instead of source text of deleted files.
   - Python BDD steps that read the deleted files now read the stack composition.
4. **Verify:**
   - Before/after synth must be identical apart from `Metadata` for `prod`, `stage=staging`, and with `alertEmail`, `sesSourceEmail`, `certificateArn` and `reservedConcurrentExecutions` set.
   - Run `cdk diff IdentityServiceStack` and `platform-ci aws-preflight --fail-on-replacement`, and record the results (account redacted) in the PR.

`deploy.yml` runs on every push to `main`, so merging this PR deploys.

## Acceptance Criteria

```gherkin
Scenario: The platform-cdk swap synthesizes identical templates and a zero-replacement live diff
  Given infra/package.json pins @srmccray/platform-cdk by git+https 40-char SHA under ignore-scripts=true
  When Devon synthesizes IdentityServiceStack before and after the swap for prod, a non-prod stage, and with every optional input set
  Then every resource, property, and output is unchanged apart from CDK Metadata
  And cdk diff against the live stack with platform-ci aws-preflight --fail-on-replacement reports zero replacements and zero deletions

Scenario: Live auth.stephenmccray.com OIDC, JWKS, and database smoke checks pass after the cutover deploy
  Given the cutover is merged and deploy.yml has run on main
  When platform-ci smoke-check runs against https://auth.stephenmccray.com with OIDC and database checks
  Then OIDC discovery, JWKS, /healthz?check_db=true, and the portal return HTTP 200 without alias rollback
```

## Generative Property Invariants & Mutation Testing Scope
- Invariant: for every stage and optional-input combination, the post-swap template equals the pre-swap template once CDK `Metadata` is ignored. Checked by the before/after synth comparison.
- Mutation testing: n/a in this repository. The constructs live in platform-cdk, whose consumer-parity and mutation suites cover them. This repository keeps blackbox template assertions and cdk-nag `AwsSolutionsChecks`.

## Definition of Done
1. `npm test` passes in `infra/`, along with `uv run pytest --ignore=tests/e2e`, `uv run platform-ci supply-chain` and `uv run platform-ci invariants --all`. All 3 required branch-protection checks are green.
2. The PR records identical synth results and a 0-replacement, 0-deletion `cdk diff`.
3. After merge, `deploy.yml` succeeds, and `uv run platform-ci smoke-check --base-url https://auth.stephenmccray.com --check-db --check-oidc` passes.
