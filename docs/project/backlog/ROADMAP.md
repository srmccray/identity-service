# Delivery Roadmap

## Milestone 1: Core Identity, Hosted OIDC Portal (`auth.stephenmccray.com`) & `movie-ranking` v2 Launch (`PRD-0001`)
Deliver everything required to run `auth.stephenmccray.com` on AWS serverless infrastructure and launch `movie-ranking` v2 with zero embedded auth pages or per-request user DB lookups:
- **Hexagonal Foundation & Audit Outbox (`core`, `audit`)**: Async SQLAlchemy 2.0 (`asyncpg` + Lambda `NullPool`) + Alembic migrations, RFC 7807 Problem Details, `X-Request-ID` JSON logs, offline OpenAPI export, hash-chained security audit log, and transactional webhook outbox.
- **Global User Identity & Migration (`identity`)**: Email/password registration (Argon2id), transparent legacy `bcrypt` verification & on-login upgrade to Argon2id, password set/change/reset flows, `/v1/users/me` profile, admin bulk-import API preserving `movie-ranking` v1 `UUID`s, and signed `user.deleted` / `user.updated` webhooks.
- **EdDSA JWKS, OIDC + PKCE & Google Social Linking (`authn`)**: `Ed25519` asymmetric signing with `kid` rotation (`/.well-known/jwks.json`), single-use rotating refresh-token session families, OIDC discovery (`/.well-known/openid-configuration`), Authorization Code + S256 PKCE + silent SSO (`prompt=none`), and Google OAuth login + browser-bound account link/unlink.
- **Hosted Login & Account Portal (`portal`)**: S3/CloudFront web UI at `auth.stephenmccray.com` (`/login`, `/register`, `/forgot-password`, `/reset-password`, `/account`) with per-client app branding (*"Sign in to Movie Ranking"*).
- **Downstream FastAPI SDK & AWS CDK Stack (`sdk`, `infra`)**: Installable `identity-client` Python package (`CurrentPrincipal` offline JWKS verifier + webhook signature verifier) and AWS CDK serverless stack (CloudFront + S3 OAC + edge-cached `/.well-known/*` + HTTP API + ARM64 Python 3.13 Lambda + SSM SecureString).

## Milestone 1b: Production Go-Live on `auth.stephenmccray.com` & Automated CI/CD Pipeline (`PRD-0003`)
Harden AWS deployment automation, custom domain TLS, SES email delivery, and SSM parameter bootstrapping so merging to `main` deploys cleanly to `https://auth.stephenmccray.com`:
- **Production SES Email Wiring (`identity`)**: Auto-select `SESEmailSender` when `SES_SOURCE_EMAIL` is set and format clickable `{issuer}/reset-password?token=...` reset links.
- **Custom Domain TLS, Route 53 & CI/CD Automation (`infra`)**: CloudFront custom domain + ACM certificate + optional Route 53 Alias records, offline UV workspace Lambda packaging (`identity-client`), automated Alembic migrations, and dry-runnable SSM bootstrap + Go-Live runbook.

## Milestone 1c: Pre-Deploy Guardrails, Artifact & Migration Verification & Release Hygiene (`PRD-0004`)
Close the pre-merge deployment verification blind spot ahead of Milestone 2 so container, CDK, PostgreSQL migration, concurrency, hook, and SpecOps drift failures are caught before `main`:
- **P0 Pre-Merge Deploy Gates (`infra`, `core`)**: Real ARM64 Lambda container build + `lambda_handler.handler` smoke invocation + zip size budget in PR CI; `tsc --noEmit`, offline `cdk synth`, and `aws-cdk-lib/assertions` template verification; PostgreSQL 16 Alembic `upgrade`/`downgrade`/`upgrade` CI gate + `<= 32` char single-head revision invariants; `deploy.yml` `concurrency` lock, widened `ci.yml` path filters, and `main` branch protection verification.
- **P1 Local Hook Parity & Rollback Safety (`infra`)**: Version-controlled `pre-commit`/`pre-push` hook installer matching `specops.toml` `preflight` (`ruff`, `bash -n`/optional `shellcheck`, `pytest`, Node tests, conditional `tsc`/`cdk synth`), plus deep multi-endpoint post-deploy smoke checks (`/healthz`, `/.well-known/jwks.json`, `/.well-known/openid-configuration`, Portal `/`) with Lambda `live` alias rollback.
- **P2 SpecOps Hygiene & Traceability (`core`)**: Automated `REGISTRY.md` completeness and relative Markdown link checks in `scripts/ci_invariants.py`, stale `PRD-0001` link repairs, backfilled BDD traceability for `ALLOW_PASSWORD_AUTH`/`ALLOWED_EMAILS`, and updated Diataxis infra docs for hooks, gates, and rollback.

## Milestone 2: Shared Workspaces/Groups, RBAC, Passkeys/MFA & M2M Credentials (`PRD-0002`)
Expand `auth.stephenmccray.com` with collaborative workspaces and step-up authentication—automatically inherited by `movie-ranking` v2 and future apps:
- **Optional Workspaces & Memberships (`tenants`)**: Create/manage shared workspaces/groups (e.g., Household Watchlist, Movie Club, B2B Org), member invitations, and workspace context switching without forcing org creation on personal users.
- **Workspace & App RBAC (`authz`)**: Built-in (`owner`, `admin`, `editor`, `viewer`) and custom `resource:action` roles, token role/permission claims, and `/v1/authz/evaluate` policy checks.
- **WebAuthn Passkeys & TOTP MFA (`authn`, `portal`)**: Passkey registration/sign-in and TOTP MFA step-up inside the Hosted Portal with `amr` claim propagation.
- **M2M Service Accounts & Upstream Enterprise OIDC (`authn`)**: OAuth2 Client Credentials + rotatable scoped API keys and generic upstream OIDC federation.

## Milestone 3: Lambda Container Images, Downstream Integration Kit & Admin Operations Console (`PRD-0005`)
Executed in **Track C → Track A → Track B** order to modernize deployment packaging and CI/docs first, deliver a turnkey downstream integration contract ahead of `movie-ranking` v2, and add day-two admin and key-rotation tooling:
- **Track C — Platform & Infrastructure Modernization (`infra`, `docs`)**: Multi-stage ARM64 Lambda container image (`Dockerfile`), CDK-managed ECR repository (10-image lifecycle rule) with zero-downtime `Zip` → `Image` cutover (`ADR-0018`), Node 24 GitHub Actions upgrades, full `portal/tests/*.test.mjs` CI/hook wiring, and self-contained GitHub Pages Diataxis docs build.
- **Track A — Downstream Integration Kit & Browser E2E (`authn`, `sdk`, `portal`)**: OIDC client CRUD APIs & idempotent `scripts/seed_clients.py` with `movie-ranking` manifest, `identity-client` `0.2.0` packaging + standalone `examples/reference-app/`, and headless Chromium Playwright E2E tests against the real Hosted Portal SPA (`ADR-0006`).
- **Track B — Admin & Security Operations (`audit`, `identity`, `authn`, `portal`)**: Filtered audit search & webhook DLQ replay APIs, admin user disable/enable & emergency session revocation (no DB migration), overlapping `Ed25519` key rotation & pruning CLI, and the Hosted `/admin` Operations Console with `sessionStorage`-only credentials.

## Milestone 3b: Autonomous Delivery Hardening, AWS Preflight & Quality Gates (`PRD-0006`)
Close the remaining AWS control-plane, quality-gate, and operational-hygiene gaps for fully reliable autonomous delivery:
- **P0 — Production-Only Blind Spots (`infra`)**: DB/SSM-aware `/healthz?check_db=true` post-deploy smoke checks with cold-start resilience, path-scoped `deploy.yml` / `deploy-pages.yml` workflows (skipping AWS rollouts on docs-only merges), and PR-time `cdk diff` replacement checks + IAM policy simulation + multi-stage `IdentityServiceStack-staging`.
- **P1 — Code, Mutation & Supply-Chain Gates (`core`, `infra`)**: Strict `mypy` static type checking, automated `mutmut` `>=80%` mutation testing CI workflow, `pip-audit`, `cdk-nag`, High/Critical container CVE scanning, and Dependabot.
- **P2 — Process, Maintainability & Observability (`core`, `infra`)**: Proactive modular decomposition of `oidc_service.py`, `session_service.py`, `google_service.py`, and `identity-service-stack.ts` below 320 lines, scheduled synthetic production canary workflow, small-PR isolated-infra cutover rules in `AGENTS.md`, and Milestone 3b Diataxis docs + BDD capstone.

- Milestone completion date: 2026-12-18 (Horizon closed for PRD-0001 — Core Identity, OIDC Provider, Hosted Auth Portal & Movie-Ranking v2 Integration — Complete with 100% delivery).

- Milestone completion date: 2026-12-18 (Horizon closed for PRD-0003 — Production Go-Live on auth.stephenmccray.com & Automated CI/CD Pipeline — Complete with 100% delivery).

- Milestone completion date: 2026-12-18 (Horizon closed for PRD-0004 — Pre-Deploy Guardrails, Artifact & Migration Verification, and Release Hygiene — Complete with 100% delivery).

- Milestone completion date: 2026-12-19 (Horizon closed for PRD-0002 — Collaborative Workspaces, Scoped RBAC, WebAuthn Passkeys/MFA & M2M Credentials — Complete with 100% delivery).

- Milestone completion date: 2026-12-19 (Horizon closed for PRD-0005 — Lambda Container Images, Downstream Integration Kit & Admin Operations Console — Complete with 100% delivery).

- Milestone completion date: 2026-12-19 (Horizon closed for PRD-0006 — Autonomous Delivery Hardening, AWS Preflight & Quality Gates — Complete with 100% delivery).

## Milestone 3c: Supply-Chain Pinning, Lockfile Hardening & Periodic Dependency Review (`PRD-0007`)
Eliminate floating `latest`/`^`/`>=` installs, mutable CI/container tags, and noisy automatic bot PRs in favor of cryptographic pinning and periodic human-reviewed updates (`ADR-0020`, Persona: Sam):
- **P0 — Locked Python & Node/CDK Dependencies (`US-0021`)**: Exact pins in `infra/package.json`, committed `infra/package-lock.json`, `infra/.npmrc` (`ignore-scripts=true`), `npm ci --ignore-scripts` + `npm audit`; `ruff`/`mypy`/`pip-audit` locked in `uv.lock` (zero unpinned `uvx`), exact root app Python pins, and full runtime+dev `pip-audit`.
- **P1 — Immutable Actions, Docker Digests & Pinning Invariants (`US-0022`)**: 40-char commit SHA pins for all GitHub Actions + exact `setup-uv` version, `@sha256:` digests on all Docker images + `--require-hashes` wheel verification in `Dockerfile`, and automated `scripts/ci_invariants.py --supply-chain` + zero external CDN checks in `portal/`.
- **P2 — Periodic Human-Reviewed Audit & Governance (`US-0023`)**: Disable auto-PR Dependabot (`open-pull-requests-limit: 0`) while keeping passive security alerts, add read-only monthly `dependency-audit.yml` + `scripts/dependency_audit.py` enforcing a `>= 7 day` release-age cooldown, Diataxis runbook (`docs/how-to/infra/dependency-review.md`), `AGENTS.md` policy, and Milestone 3c BDD capstone.

- Milestone completion date: 2026-12-19 (Horizon closed for PRD-0007 — Supply-Chain Pinning, Lockfile Hardening & Periodic Dependency Review — Complete with 100% delivery).

## Milestone 4: Operational Wiring Verification, Acyclic DDD Composition Root & Modularity Hygiene (`PRD-0008`)
Small polish milestone clearing live schedule verification, read-only AWS preflight IAM provisioning, DDD cycles, and modularity watch-zone warnings before onboarding downstream apps (`ADR-0021`, Persona: Devon & Sam):
- **P0 — Operational Wiring (`US-0024`)**: Dry-run and verify `canary.yml`, `mutation.yml`, and `dependency-audit.yml` via `workflow_dispatch`; provision CDK-managed read-only `GitHubActionsPreflightRole` (`PreflightRoleArn`) in `infra/lib/deploy-role.ts` and document optional `AWS_PREFLIGHT_ROLE_ARN`, `SES_SOURCE_EMAIL`, and `ALERT_EMAIL` wiring.
- **P1 — Architecture & Modularity Hygiene (`US-0025`)**: Extract FastAPI composition root (`app.py`, `milestone2_wiring.py`, `openapi_export.py`) into `src/composition/` to clear all 5 `core <-> <bc>` cycles; split 4 Danger Zone files (`src/tenants/service.py`, `src/authn/federation.py`, `tests/test_core_foundation.py`, `packages/identity-client/tests/test_sdk_frontdoor.py`) below 320 lines; update docs and add Milestone 4 BDD capstone.

- Milestone completion date: 2026-12-19 (Horizon closed for PRD-0008 — Operational Wiring Verification, Acyclic DDD Composition Root & Modularity Hygiene — Complete with 100% delivery).

## Milestone 5: Local Developer Experience & Integration Sandbox (`PRD-0009`)
Make `identity-service` fast to iterate on and safe to prototype new systems against before production integration (`ADR-0022`, Personas: Theo, Nina, Atlas & Devon):
- **P0 — Safe, 100%-Local Postgres Sandbox (`US-0030`, `US-0026`)**: `app_env` profile with a structural production safety guard (`TASK-0065`), digest-pinned local PostgreSQL 16 `compose.dev.yml` + per-worktree database resolver (`TASK-0072`), and one-command `scripts/dev.py up/doctor/reset` defaulting to `--db postgres` with persistent dev keys, local issuer, and per-worktree port/DB isolation (`TASK-0066`).
- **P1 — Seed, Tokens, Mail, Webhooks & Offline SDK Kit (`US-0027`, `US-0028`, `US-0029`)**: Declarative idempotent dev seed, `/_dev/login-as` + token minting, file-backed dev mailbox, local webhook auto-delivery, and `identity_client.testing` (`TASK-0067`–`TASK-0071`).
- **P2 — Fidelity & Docs (`US-0026`, `US-0028`)**: Configurable upstream IdP + local mock IdP (`TASK-0073`), and Diataxis docs (including optional external `DATABASE_URL`/Neon note) + Milestone 5 BDD capstone (`TASK-0074`).

- Milestone completion date: 2026-12-20 (Horizon closed for PRD-0009 — Local Developer Experience & Integration Sandbox — Complete with 100% delivery).

## Milestone 6: Shared Platform CI Migration (`PRD-0010`, `US-0032`, `US-0033`, `TASK-0076`, `TASK-0077`, `ADR-0023`)
- **CI Guardrails & Hooks Cutover (`TASK-0076`)**: Adopt dev-only 40-char SHA-pinned `srmccray/platform-ci`, `[tool.platform_ci.*]` config, `ci.yml` composite actions, and `platform-ci hooks install`.
- **Reusable Workflows & Live Verification (`TASK-0077`)**: Relocate required PR checks into `ci.yml`, migrate `deploy.yml`, `canary.yml`, `deploy-pages.yml`, `mutation.yml`, and `dependency-audit.yml` to SHA-pinned reusable workflows, retire extracted scripts, and verify live `https://auth.stephenmccray.com` OIDC/JWKS/DB smoke checks.

- Milestone completion date: 2026-12-23 (Horizon closed for PRD-0010 — Shared Platform CI Cutover — Complete with 100% delivery).

## Milestone 7: Shared Platform CDK Migration (`PRD-0011`, `US-0034`, `TASK-0078`, `ADR-0024`)
- **Zero-Replacement Infra Swap (`TASK-0078`)**: Compose `IdentityServiceStack` from `@srmccray/platform-cdk` pinned by 40-char SHA, delete the duplicated `infra/lib` constructs, prove identical synth output and a 0-replacement live `cdk diff`, and verify live OIDC/JWKS/DB smoke checks.

- Milestone completion date: 2026-12-24 (Horizon closed for PRD-0011 — Shared Platform CDK Cutover — Complete with 100% delivery; zero-replacement deploy in #48).

## Milestone 7b: Post-Extraction Hygiene, Consumer Contracts & TLS Hardening (`TASK-0079`–`TASK-0085`)
- **Hook-Test Isolation & `platform-ci` Sync (`TASK-0080`, `TASK-0081`)**: Isolate `tests/test_git_hooks.py` from inherited `GIT_*` environment variables, bump `platform-ci` SHA for worktree-safe hooks, and prune stale merged Milestone 5 remote branches.
- **Real PR `cdk diff` Gate (`TASK-0085`)**: Bump `platform-ci` to `6c37191` (upstream TASK-0023–TASK-0025) so `pr-aws-preflight` diffs from `infra/` and rejects empty diffs, and `spec-ops worktree finish` passes the pre-commit graph check.
- **TLS-Only S3 & SNS Policies (`TASK-0079`)**: Enable `platform-cdk` default `enforceSSL: true` on `PortalBucket` and `ApiMonitoring` alarm topic with zero replacements and remove obsolete `cdk-nag` suppressions.
- **Legacy Cleanup, Consumer Contracts & Docs Sync (`TASK-0082`, `TASK-0083`, `TASK-0084`)**: Remove orphaned root `package.json`/`neon.ts`, `scripts/package_lambda.sh`, and `.pre-commit-config.yaml`; consolidate duplicated `platform_ci.*` internal unit tests into thin CLI consumer contracts; synchronize `docs/operating-manual.md`, `README.md`, `infra/README.md`, Diataxis infra docs, and agent rule files.

- Milestone completion date: 2026-12-24 (Horizon closed for Milestone 7b — Post-Extraction Hygiene, Consumer Contracts & TLS Hardening — Complete with 100% delivery).

