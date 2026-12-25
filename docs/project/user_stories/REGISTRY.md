# User Story Registry

| ID | Title | Persona | Target BC | Governing PRD | Status |
|---|---|---|---|---|---|
| [US-0001](accepted/us-0001-global-user-registration-password-lifecycle-and-migration.md) | Global User Registration, Password Lifecycle, and Legacy Bcrypt Migration | Elena | `identity` | `PRD-0001` | Accepted |
| [US-0002](accepted/us-0002-eddsa-jwks-oidc-pkce-and-rotating-refresh-sessions.md) | EdDSA JWKS Discovery, OIDC S256 PKCE Exchange, and Rotating Refresh Session Families | Elena | `authn` | `PRD-0001` | Accepted |
| [US-0003](accepted/us-0003-google-social-signin-and-browser-bound-linking.md) | Google Social Sign-In and Browser-Bound Account Linking and Unlinking | Elena | `authn` | `PRD-0001` | Accepted |
| [US-0004](accepted/us-0004-hosted-auth-portal-and-multi-app-silent-sso.md) | Hosted Auth & Account Portal (`auth.stephenmccray.com`) with Multi-App Silent SSO | Elena | `portal` | `PRD-0001` | Accepted |
| [US-0005](accepted/us-0005-zero-db-jwks-and-webhook-verification-fastapi-sdk.md) | Zero-DB Offline JWKS Token and Webhook Verification via `identity-client` FastAPI SDK | Priya | `sdk` | `PRD-0001` | Accepted |
| [US-0006](accepted/us-0006-hash-chained-audit-webhook-outbox-and-serverless-cdk.md) | Hash-Chained Security Audit Trail, Webhook Outbox, and Serverless CDK Deployment | Devon | `audit` | `PRD-0001` | Accepted |
| [US-0007](accepted/us-0007-optional-shared-workspaces-and-invitations.md) | Optional Shared Workspaces, Group Invitations, and Membership Isolation | Marcus | `tenants` | `PRD-0002` | Accepted |
| [US-0008](accepted/us-0008-workspace-and-app-rbac-permission-evaluation.md) | Workspace and Application RBAC Roles and Deterministic Permission Evaluation | Marcus | `authz` | `PRD-0002` | Accepted |
| [US-0009](accepted/us-0009-passkeys-totp-mfa-m2m-keys-and-oidc-federation.md) | WebAuthn Passkeys, TOTP MFA Step-Up, Scoped M2M API Keys, and Upstream OIDC Federation | Elena | `authn` | `PRD-0002` | Accepted |
| [US-0010](accepted/us-0010-production-ses-password-reset-email-delivery.md) | Production SES Password Reset Email Delivery and Clickable Portal Links | Elena | `identity` | `PRD-0003` | Accepted |
| [US-0011](accepted/us-0011-custom-domain-tls-and-automated-cicd-go-live.md) | Custom Domain TLS, Offline Workspace Packaging, and Automated CI/CD Go-Live | Devon | `infra` | `PRD-0003` | Accepted |
| [US-0012](accepted/us-0012-pre-deploy-container-cdk-synth-and-postgres-ci-gates.md) | Pre-Deploy Container Smoke, CDK Synthesis, and PostgreSQL Migration CI Gates | Devon | `infra` | `PRD-0004` | Accepted |
| [US-0013](accepted/us-0013-local-preflight-hooks-and-post-deploy-rollback-safety.md) | Local Preflight Hooks and Post-Deploy Lambda Alias Rollback Safety | Devon | `infra` | `PRD-0004` | Accepted |
| [US-0014](accepted/us-0014-specops-portfolio-hygiene-and-access-policy-traceability.md) | SpecOps Portfolio Hygiene and Access-Policy Traceability | Devon | `core` | `PRD-0004` | Accepted |
| [US-0015](accepted/us-0015-lambda-container-images-node24-ci-and-live-docs.md) | Lambda Container Images, Node 24 CI Workflows, and Live Diataxis Docs | Devon | `infra` | `PRD-0005` | Accepted |
| [US-0016](accepted/us-0016-downstream-integration-kit-client-seeding-and-playwright-e2e.md) | Downstream Integration Kit, Declarative Client Seeding, and Playwright E2E | Priya | `sdk` | `PRD-0005` | Accepted |
| [US-0017](accepted/us-0017-admin-ops-console-dlq-replay-and-ed25519-key-rotation.md) | Admin Operations Console, Webhook DLQ Replay, and Ed25519 Key Rotation | Devon | `audit` | `PRD-0005` | Accepted |
| [US-0018](accepted/us-0018-aws-preflight-path-scoped-deploys-and-db-smoke-checks.md) | AWS Preflight, Path-Scoped Deploys, and DB-Aware Smoke Checks | Devon | `infra` | `PRD-0006` | Accepted |
| [US-0019](accepted/us-0019-static-typing-mutation-enforcement-and-supply-chain-gates.md) | Static Typing, Mutation Enforcement, and Supply-Chain Security Gates | Devon | `core` | `PRD-0006` | Accepted |
| [US-0020](accepted/us-0020-proactive-refactoring-synthetic-canary-and-small-pr-governance.md) | Proactive Refactoring, Synthetic Canary, and Small-PR Governance | Devon | `core` | `PRD-0006` | Accepted |
| [US-0021](accepted/us-0021-locked-python-and-node-dependencies-with-zero-floating-installs.md) | Locked Python and Node Dependencies with Zero Floating Installs | Sam | `infra` | `PRD-0007` | Accepted |
| [US-0022](accepted/us-0022-immutable-github-actions-shas-and-docker-digest-pinning.md) | Immutable GitHub Actions SHAs, Docker Digests, and Pinning Invariants | Sam | `infra` | `PRD-0007` | Accepted |
| [US-0023](accepted/us-0023-periodic-human-reviewed-dependency-audit-and-cooldown-governance.md) | Periodic Human-Reviewed Dependency Audit and Cooldown Governance | Sam | `core` | `PRD-0007` | Accepted |
| [US-0024](accepted/us-0024-verified-scheduled-workflows-and-readonly-aws-preflight-role.md) | Verified Scheduled Workflows and Read-Only AWS Preflight Role | Devon | `infra` | `PRD-0008` | Accepted |
| [US-0025](accepted/us-0025-acyclic-ddd-composition-root-and-zero-danger-zone-modularity.md) | Acyclic DDD Composition Root and Zero Danger-Zone Modularity | Devon | `core` | `PRD-0008` | Accepted |
| [US-0026](accepted/us-0026-one-command-local-sandbox-with-stable-keys-local-issuer-and-worktree-isolation.md) | One-Command Local Sandbox with Stable Keys, Local Issuer and Worktree Isolation | Atlas | `devkit` | `PRD-0009` | Accepted |
| [US-0027](accepted/us-0027-declarative-dev-seed-impersonation-login-and-dev-token-minting.md) | Declarative Dev Seed, Impersonation Login and Dev Token Minting | Nina | `devkit` | `PRD-0009` | Accepted |
| [US-0028](accepted/us-0028-local-dev-mailbox-webhook-auto-delivery-and-offline-upstream-idp.md) | Local Dev Mailbox, Webhook Auto-Delivery and Offline Upstream IdP | Theo | `devkit` | `PRD-0009` | Accepted |
| [US-0029](accepted/us-0029-offline-identity-client-testing-kit-for-new-systems.md) | Offline identity-client Testing Kit for New Systems | Nina | `sdk` | `PRD-0009` | Accepted |
| [US-0030](accepted/us-0030-production-safety-guard-for-developer-features.md) | Production Safety Guard for Developer Features | Devon | `core` | `PRD-0009` | Accepted |
| [US-0031](accepted/us-0031-per-client-allowed-auth-methods-and-idp-hint.md) | Per-Client Allowed Auth Methods and OIDC idp_hint=google Routing | Sam | `authn` | `PRD-0001` | Accepted |
| [US-0032](accepted/us-0032-migrate-ci-guardrails-and-hooks-to-platform-ci.md) | Migrate CI guardrails, hooks, and ci.yml to SHA-pinned platform-ci | Sam | `core` | `PRD-0010` | Accepted |
| [US-0033](accepted/us-0033-migrate-deploy-canary-pages-mutation-and-audit-workflows-to-platform-ci.md) | Migrate deploy, canary, pages, mutation, and dependency-audit workflows to platform-ci | Devon | `infra` | `PRD-0010` | Accepted |
| [US-0034](accepted/us-0034-cut-infra-over-to-sha-pinned-platform-cdk-with-zero-replacements.md) | Cut infra over to SHA-pinned platform-cdk with zero replacements | Devon | `infra` | `PRD-0011` | Accepted |
| [US-0035](accepted/us-0035-reusable-stateless-cookie-bff-and-edge-viewer-gate-in-identity-client.md) | Reusable Stateless Cookie BFF, Edge Viewer-Gate, and Offline BFF Testing in `identity-client` | Priya | `sdk` | `PRD-0012` | Accepted |
