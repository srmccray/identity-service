---
id: '0005'
title: Lambda Container Images, Downstream Integration Kit & Admin Operations Console
status: Shipped
shipped_date: 2026-12-19
created: 2026-12-19
target_persona: Devon, Priya
component: infra
---

# PRD-0005 — Lambda Container Images, Downstream Integration Kit & Admin Operations Console

## Who this is for

- **Devon (Serverless Platform & Security Operator)**: Wants modern ARM64 Lambda container-image deployments without zip-size ceilings, Node 24-ready GitHub Actions with full Portal test coverage and live GitHub Pages docs, plus self-service operational tooling for audit search, webhook DLQ replay, user/session containment, and zero-downtime `Ed25519` key rotation.
- **Priya (Downstream App Architect)**: Needs a turnkey, verified downstream integration kit—declarative OIDC client seeding, packaged `identity-client` `0.2.0` SDK, a working reference FastAPI relying-party app, and Playwright headless Chromium E2E tests—so `movie-ranking` v2 (and future apps) can integrate against `auth.stephenmccray.com` cleanly on day one even before `movie-ranking` v2 exists.

## What the person cannot do today

- Production Lambda deployments still rely on `scripts/package_lambda.sh` zip archives (capped at 35 MB budget / 50 MB direct upload / 250 MB unzipped), introducing bespoke zip-packaging friction instead of a standard multi-stage ARM64 `Dockerfile` and ECR repository.
- GitHub Actions workflows still pin older Node 20 action versions, only run `portal/tests/portal.test.mjs` (skipping `portal_m2.test.mjs`), and skip GitHub Pages docs deployment whenever `spec-ops` CLI is absent on the runner.
- There are no `GET`/`PATCH`/`DELETE` admin endpoints for OIDC clients or a declarative idempotent client seeder for `movie-ranking` v2; `identity-client` remains at `0.1.0` without a verified reference relying-party app or Playwright headless browser E2E suite fulfilling ADR-0006.
- Operators must query the database or craft ad-hoc requests to inspect filtered audit events (`subject_id`, time window, descending order), manage/delete webhooks or replay failed outbox DLQ entries, disable accounts or force-revoke all user sessions, or perform overlapping `Ed25519` key rotations and safe retired-key pruning. There is no hosted `/admin` operations console.

## What good looks like

Execution follows the approved **Track C → Track A → Track B** order:

### Track C — Platform & Infrastructure Modernization (`US-0015`)
1. **AWS Lambda Container Images, ECR & Zero-Downtime Cutover (`ADR-0018`)**: Replace zip packaging with a multi-stage ARM64 `Dockerfile` (`public.ecr.aws/lambda/python:3.13` + `uv --frozen`), a CDK-managed ECR repository (`identity-service-api`, retaining the latest 10 images), and `lambda.DockerImageFunction` with `LiveAlias`. Because AWS Lambda cannot change `PackageType` in-place from `Zip` to `Image` and hardcoded `functionName` prevents CloudFormation replacement, use a new/CFN-managed function name (e.g., `identity-service-api-img`) for zero-downtime cutover.
2. **CI Node 24 Upgrades, Full Portal Test Wiring & Live GitHub Pages Docs**: Upgrade GitHub Actions across `ci.yml`, `deploy.yml`, and `deploy-pages.yml` to Node 24-compatible versions, execute all `portal/tests/*.test.mjs` suites in CI/deploy/pre-push, and build Diataxis docs + `openapi.json` for GitHub Pages using a self-contained repository build script (no external `spec-ops` runner requirement).

### Track A — Downstream Integration Kit & Browser E2E (`US-0016`)
*Delivers 100% of the integration contract without requiring `movie-ranking` v2 to exist yet.*
3. **OIDC Client Lifecycle APIs & Declarative Seed CLI**: Add `GET /v1/admin/clients`, `PATCH /v1/admin/clients/{client_id}`, and `DELETE /v1/admin/clients/{client_id}` with audit events, plus idempotent `scripts/seed_clients.py` (`--config`, `--dry-run`, `--apply`) and a `movie-ranking` client manifest (localhost + `https://movies.stephenmccray.com` redirects & branding).
4. **`identity-client` `0.2.0` Packaging & Reference Relying-Party App**: Bump `packages/identity-client` to `0.2.0` (including `ws_id`, `ws_role`, `perms`, `require_permission`) with verified `uv build` wheel/sdist checks, and add `examples/reference-app/` demonstrating OIDC + S256 PKCE login, offline `CurrentPrincipal` JWKS verification, `require_permission(...)`, and signed `user.deleted` webhook verification.
5. **Playwright Headless Browser E2E Suite**: Add `playwright` (dev-only) and Chromium E2E tests (`tests/e2e/`) exercising the real `portal/` SPA served by local `uvicorn` across login/register, full OIDC + PKCE browser redirect loop, `/workspaces` switcher & `?invite=` acceptance, TOTP enrollment + `/mfa-challenge` step-up, and `/account` session revocation (ADR-0006).

### Track B — Admin & Security Operations (`US-0017`)
6. **Enhanced Audit Search & Webhook DLQ Replay APIs**: Extend `GET /v1/audit-events` with `subject_id`, `since`, `until`, and `order=desc|asc`. Add `PATCH /v1/admin/webhooks/{id}`, `DELETE /v1/admin/webhooks/{id}`, `GET /v1/admin/webhooks/outbox` (status filter), and `POST /v1/admin/webhooks/outbox/{id}/replay`.
7. **Admin User & Session Operations APIs**: Add `GET /v1/admin/users` (paginated email/status search), `PATCH /v1/admin/users/{user_id}` (disable/enable via existing `UserModel.is_active`—no Alembic migration required; disabled users blocked from login, refresh, and OIDC authorize), and `POST /v1/admin/users/{user_id}/revoke-sessions` with audit events.
8. **Overlapping `Ed25519` Key Rotation & Pruning CLI**: Add `scripts/rotate_signing_key.py` (`--dry-run` / `--apply`, `--new-kid`, `--prune-kid`, SSM or JSON file target) to promote a new `active_kid` while retaining previous keys for overlapping verification and safely pruning retired keys (forbidding pruning `active_kid` or leaving `<1` key).
9. **Hosted Admin Operations Console (`/admin`)**: Add a modular `/admin` route to the Hosted Portal (`api_admin.js`, `views/admin.js`, `views/admin_sections.js`, each `<400` lines) holding the operator-entered `X-Admin-Key` exclusively in `sessionStorage` (never `localStorage`, never hardcoded), providing Audit Log + 1-click Hash-Chain Verify, Webhooks & DLQ Replay/Dispatch, Users & Force-Revoke Sessions, and OIDC Clients tabs.

### Approved Dev-Only Dependencies (`ADR-0011`)
- Explicitly approved by user on 2026-12-19: dev-only `playwright` (for `TASK-0038`) and, if needed, a lightweight Python static docs builder (e.g., `markdown` / `mkdocs`, dev-only, for `TASK-0035`) with zero Lambda runtime impact.

## What this does not do

- Does not implement the `movie-ranking` v2 application repository itself.
- Does not introduce Kubernetes/EKS infrastructure (remains serverless AWS Lambda + API Gateway HTTP API + CloudFront + S3 per ADR-0015 and ADR-0018).
- Does not add new social identity providers, email verification enforcement, magic-link/OTP login, or SCIM provisioning.
- Does not persist admin operator credentials in browser `localStorage`, cookies, source code, or git commits.

## Checkable Outcomes

1. PR CI builds the ARM64 Lambda container image from `Dockerfile`, smoke-invokes `lambda_handler.handler` inside the image returning HTTP `200`, and CDK synthesizes `DockerImageFunction` + ECR repository (10-image lifecycle rule) + zero-downtime function cutover + ECR deploy IAM permissions.
2. `ci.yml`, `deploy.yml`, and `deploy-pages.yml` use Node 24-compatible action versions, execute all `portal/tests/*.test.mjs` suites, and build Diataxis static docs + `openapi.json` without requiring a pre-installed `spec-ops` CLI on runners.
3. `GET`/`PATCH`/`DELETE` `/v1/admin/clients` endpoints work with audit logging and `scripts/seed_clients.py` idempotently seeds clients in `--dry-run` and `--apply` modes.
4. `identity-client` builds cleanly at version `0.2.0` (`uv build`), and `examples/reference-app/` passes automated tests covering OIDC PKCE, offline JWKS `CurrentPrincipal`, `require_permission(...)`, and signed `user.deleted` webhook verification.
5. Playwright headless Chromium E2E tests pass against a real local `uvicorn` backend serving `portal/` across login/register, OIDC + PKCE loop, workspaces & invitations, TOTP enrollment + `/mfa-challenge`, and session revocation.
6. Audit search (`subject_id`, `since`, `until`, `order`), webhook update/delete, outbox filtering, and DLQ replay APIs pass blackbox frontdoor and property tests.
7. Admin user search, disable/enable enforcement (blocking login, refresh, and authorize), and emergency session revocation pass blackbox tests with no new database migration.
8. `scripts/rotate_signing_key.py` rotates keys with overlapping verification and refuses to prune `active_kid` or leave zero keys.
9. Portal `/admin` renders cleanly, stores operator `<admin-key>` exclusively in `sessionStorage`, and exercises all four operational tabs without exceeding file-length limits (`<400` lines warning / `<500` hard limit).
10. Diataxis guides cover downstream integration, `/admin` + key rotation runbook, and Lambda Container Image / ECR operations, with `pytest-bdd` coverage for `US-0015`–`US-0017`.

## Linked User Stories

- [US-0015: Lambda Container Images, Node 24 CI Workflows, and Live Diataxis Docs](../../user_stories/accepted/us-0015-lambda-container-images-node24-ci-and-live-docs.md)
- [US-0016: Downstream Integration Kit, Declarative Client Seeding, and Playwright E2E](../../user_stories/accepted/us-0016-downstream-integration-kit-client-seeding-and-playwright-e2e.md)
- [US-0017: Admin Operations Console, Webhook DLQ Replay, and Ed25519 Key Rotation](../../user_stories/accepted/us-0017-admin-ops-console-dlq-replay-and-ed25519-key-rotation.md)

## Implementing Backlog Tasks

- `TASK-0034`: Lambda Container Image, ECR Repository, and Zero-Downtime Cutover (`infra`)
- `TASK-0035`: GitHub Actions Node 24 Upgrades, Full Portal Tests, and GitHub Pages Docs (`infra`)
- `TASK-0036`: OIDC Client Lifecycle APIs and Declarative Seed CLI (`authn`)
- `TASK-0037`: `identity-client` `0.2.0` Packaging and Reference Relying-Party App (`sdk`)
- `TASK-0038`: Playwright Headless Browser E2E Suite for Portal and OIDC Flows (`portal`)
- `TASK-0039`: Enhanced Audit Search and Webhook DLQ Replay APIs (`audit`)
- `TASK-0040`: Admin User Management and Emergency Session Revocation APIs (`identity`)
- `TASK-0041`: Overlapping `Ed25519` Key Rotation and Pruning CLI (`authn`)
- `TASK-0042`: Hosted Admin Operations Console Portal UI (`/admin`) (`portal`)
- `TASK-0043`: Milestone 3 Diataxis Docs and Full E2E/BDD Capstone (`core`)
