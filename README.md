# identity-service

Serverless OIDC identity provider, hosted authentication portal ([`auth.stephenmccray.com`](https://auth.stephenmccray.com)), Google & enterprise OIDC federation, optional workspaces & RBAC, WebAuthn passkeys & TOTP MFA, M2M service accounts, tamper-evident audit logging, and the zero-DB `identity-client` FastAPI SDK.

Built on AWS CloudFront + S3 (OAC), API Gateway HTTP API, ARM64 Python 3.13 Lambda Container Images (ECR), PostgreSQL, and AWS SSM Parameter Store.

| Resource | URL |
|---|---|
| **Production Service & Portal** | `https://auth.stephenmccray.com` (`/login`, `/register`, `/account`, `/workspaces`, `/mfa-challenge`, `/admin`) |
| **OIDC Discovery** | `https://auth.stephenmccray.com/.well-known/openid-configuration` |
| **Edge-Cached Public JWKS** | `https://auth.stephenmccray.com/.well-known/jwks.json` |
| **OpenAPI Schema** | `https://auth.stephenmccray.com/openapi.json` (and bundled on GitHub Pages) |
| **Documentation & Living Visualizer** | `https://srmccray.github.io/identity-service/` |
| **Readiness Probe** | `https://auth.stephenmccray.com/healthz?check_db=true` |

---

## Leverage This System by Consumer / Process

Jump straight to the guide matching the process or application you are building:

| Consumer / Process | Start Here | What It Covers |
|---|---|---|
| **Local Sandbox & New-App Prototyping** | [Local Sandbox Tutorial](docs/tutorials/02-local-sandbox-in-5-minutes.md) · [Test a New System Locally](docs/how-to/sdk/test-new-system-locally.md) · [DevKit Reference](docs/reference/devkit/index.md) | `scripts/dev.py up`, local PostgreSQL 16, persistent dev keys, seeded data, mailbox, webhooks, mock IdP, `identity_client.testing` |
| **Downstream Web / FastAPI Apps** | [Integration Guide](docs/how-to/sdk/integration-guide.md) · [SDK README](packages/identity-client/README.md) · [Reference App](examples/reference-app/README.md) | Client registration, OIDC + `S256` PKCE, silent SSO (`prompt=none`), offline `EdDSA` JWT verification, workspace RBAC, signed webhooks |
| **Non-Python Services (TS/Node, Go, Rust)** | [Integration Guide](docs/how-to/sdk/integration-guide.md) · [API Reference](docs/reference/api-endpoints.md) | Language-agnostic JWKS verification, claim schema, `HMAC-SHA256` webhook verification, RFC 7807 errors |
| **M2M Workers, Cron Jobs & Scripts** | [M2M & Automation Guide](docs/how-to/authn/m2m-and-automation.md) | Service accounts, rotatable `ids_live_*` API keys, `client_credentials` & `/v1/auth/m2m/token`, key rotation |
| **User Migrations, Admin Ops & Key Rotation** | [Admin & DLQ Runbook](docs/how-to/audit/index.md) · [Key Rotation & Seeding](docs/how-to/authn/index.md) | Bulk v1 user import, audit search & hash-chain verification, webhook DLQ replay, user containment, overlapping `Ed25519` key rotation |
| **Operators, CI/CD & Autonomous Agents** | [Infra Runbook](docs/how-to/infra/index.md) · [Dependency Review Runbook](docs/how-to/infra/dependency-review.md) · [AGENTS.md](AGENTS.md) | AWS CDK deploy, preflight checks, rollback, SHA/digest pinning, periodic human-reviewed updates, SpecOps invariants |

---

## Architecture & Bounded Contexts

Managed as a UV workspace following Domain-Driven Design (DDD) with hexagonal ports and adapters:

| Directory | Bounded Context / Role |
|---|---|
| `src/core/` | Settings (env + `.env.local` + AWS SSM overlay), async SQLAlchemy 2.0 (`NullPool` on Lambda), RFC 7807 Problem Details, `X-Request-ID` JSON logs, access policy |
| `src/composition/` | Acyclic FastAPI composition root (`create_app`), Milestone 2 router wiring, and deterministic offline OpenAPI export (`ADR-0021`) |
| `src/identity/` | Global users, Argon2id + transparent legacy `bcrypt` upgrade, password lifecycle, SES email port, bulk v1 migration, account deletion |
| `src/authn/` | `Ed25519` (`EdDSA`) JWKS keyring & `kid` rotation, OIDC Discovery, Auth Code + `S256` PKCE, rotating refresh families, Google OAuth login/link, TOTP MFA, WebAuthn passkeys, M2M service accounts, upstream enterprise OIDC |
| `src/authz/` | Default-deny workspace & app RBAC (`owner`, `admin`, `editor`, `viewer`, custom `resource:action` roles, wildcard matching), workspace-scoped JWT minting |
| `src/tenants/` | Optional shared workspaces/groups, memberships, and single-use hashed invitations |
| `src/audit/` | SHA-256 hash-chained security audit trail (`/v1/audit-events/verify`), transactional webhook outbox, and DLQ replay |
| `portal/` | Zero-dependency ES-module Hosted Portal SPA (`/login`, `/register`, `/forgot-password`, `/reset-password`, `/account`, `/workspaces`, `/mfa-challenge`, `/admin`) with zero external CDN scripts |
| `src/devkit/` | Local developer sandbox, production safety guard (`app_env`), `compose.dev.yml` Postgres resolver, declarative seeder, mailbox, webhook auto-dispatch, mock IdP |
| `packages/identity-client/` | Installable `identity-client` `0.4.0` Python/FastAPI SDK (zero-DB offline JWKS verifier, Stateless Cookie BFF router, `viewerGate` edge site-cookie & rotation CLI, RBAC dependencies, webhook verifier, `identity_client.testing` kit) |
| `infra/` | AWS CDK v2 TypeScript stack (`IdentityServiceStack`, optional `-c stage=staging`) composed from SHA-pinned `@srmccray/platform-cdk` (`ADR-0024`), CloudFront + S3 OAC, HTTP API throttling, ARM64 container Lambda + ECR (`identity-service-api`), Route 53 + ACM TLS, CloudWatch alarms |
| `config/` | Declarative OIDC client manifests and local seed fixtures (`config/clients.movie-ranking.json`, `config/dev-seed.json`) |
| `examples/reference-app/` | Standalone FastAPI relying-party template integrating `identity-client` `0.3.0` |
| `docs/` | Diataxis documentation (`tutorials/`, `how-to/`, `reference/`, `explanation/`) and SpecOps PMaC artifacts (`docs/project/`) |

---

## Quickstart Snippets

### 1. FastAPI Resource Server (`identity-client` `0.4.0`)

Verify `EdDSA` JWTs offline with **zero DB queries per request** and automatic single-flight JWKS refresh on key rotation:

```python
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from identity_client import (
    IdentityClientConfig,
    JWKSClient,
    JWTVerifier,
    Principal,
    WebhookVerificationError,
    create_principal_dependency,
    require_permission,
    verify_webhook_signature,
)

cfg = IdentityClientConfig(
    issuer="https://auth.stephenmccray.com",
    audience="movie-ranking-web",
)
verifier = JWTVerifier(cfg, jwks_client=JWKSClient(cfg))
current_principal = create_principal_dependency(verifier)

app = FastAPI()

@app.get("/api/me")
async def read_me(principal: Principal = Depends(current_principal)) -> dict:
    return {"sub": principal.sub, "email": principal.email, "amr": principal.amr}

@app.post("/api/movies")
async def create_movie(
    principal: Principal = Depends(
        require_permission("movies:write", principal_dep=current_principal)
    ),
) -> dict:
    return {"ok": True, "workspace_id": principal.ws_id}

@app.post("/webhooks/identity")
async def identity_webhook(
    request: Request,
    x_identity_signature: str = Header(...),
) -> dict:
    body = await request.body()
    try:
        event = verify_webhook_signature("<webhook-secret>", body, x_identity_signature)
    except WebhookVerificationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    return {"received": event.event_id, "type": event.event_type}
```

### 1b. Offline Unit Testing (`identity_client.testing`)

```python
from identity_client.testing import LocalIssuer, TestPrincipal, create_test_principal_dependency

issuer = LocalIssuer(issuer="http://127.0.0.1:8000", audience="movie-ranking-web")
token = issuer.mint_token(TestPrincipal(sub="usr_alice", email="alice@local.dev", permissions=["movies:write"]))
# Or override FastAPI's dependency directly with zero HTTP/JWKS calls:
app.dependency_overrides[current_principal] = create_test_principal_dependency(
    TestPrincipal(sub="usr_alice", email="alice@local.dev", permissions=["movies:write"])
)
```

### 2. M2M Background Worker / Script Token Exchange

```bash
curl -sS -X POST https://auth.stephenmccray.com/v1/auth/m2m/token \
  -H "Content-Type: application/json" \
  -d '{"api_key":"<ids-live-api-key>","scope":"metrics:read","audience":"movies-api"}'
```

Or standard OAuth2 `POST /oauth/token` with `grant_type=client_credentials`. See [M2M & Automation Guide](docs/how-to/authn/m2m-and-automation.md) for service account creation, key rotation, and `httpx` examples.

### 3. Local Development

Prerequisites: Python **3.13+**, [`uv`](https://docs.astral.sh/uv/), Docker (for local PostgreSQL 16; optional if passing `--db sqlite`), and Node.js **22+** (for Portal and CDK checks).

```bash
uv sync --locked
uv run platform-ci hooks install --repo .
uv run python scripts/dev.py up
```

`dev.py up` starts a local PostgreSQL 16 container (`compose.dev.yml` on `127.0.0.1:54329` with an isolated per-worktree database `identity_dev_<slug>`), persists an Ed25519 keyring and `.local/dev.env`, runs `alembic upgrade head`, seeds `config/dev-seed.json`, and boots Uvicorn with `APP_ENV=local` and `/_dev/*` sandbox inspection endpoints enabled. Pass `--db sqlite` if Docker is unavailable.

Inner-loop helpers:

```bash
uv run python scripts/dev.py seed                        # Re-apply config/dev-seed.json idempotently
uv run python scripts/dev.py token --user owner --workspace household --perm movies:write --json  # Mint a local EdDSA access token
uv run python scripts/dev.py mail --latest               # Inspect captured password-reset & verification emails
uv run python scripts/dev.py webhooks tail --json        # Inspect delivered/pending outbound webhook events
uv run python scripts/dev.py doctor --json               # Check local sandbox readiness
```

Open `http://127.0.0.1:8000` (or the printed worktree port) for the Hosted Portal and `/docs` for interactive Swagger UI. See [Getting Started Tutorial](docs/tutorials/01-getting-started.md), [Local Sandbox in 5 Minutes](docs/tutorials/02-local-sandbox-in-5-minutes.md), and [Test a New System Locally](docs/how-to/sdk/test-new-system-locally.md).

---

## Verification & Quality Gates

```bash
uv lock --check
uv run platform-ci invariants --all && uv run platform-ci supply-chain
uv run spec-ops health --security
uv run ruff check src tests scripts packages alembic examples
uv run mypy src packages/identity-client/src scripts
uv run pytest --ignore=tests/e2e
uv run pytest tests/e2e/                                           # Playwright Chromium E2E
node --test portal/tests/*.test.mjs infra/tests/stack.test.mjs
(cd infra && npm ci --ignore-scripts && npm audit --audit-level=high && npm test && npx cdk synth --quiet)
uv run python scripts/export_openapi.py --out /tmp/openapi.json && uv run platform-ci build-docs --docs-dir docs --out /tmp/site --base-url /identity-service/ --openapi-file /tmp/openapi.json
```

---

## Runtime Configuration & Access Controls

`Settings` (`src/core/config.py`) loads init values, env vars, `.env` / `.env.local`, and AWS SSM Parameter Store (`SSM_PARAMETER_PREFIX=/identity-service/prod/`):

| Variable / SSM Parameter | Default | Description |
|---|---|---|
| `APP_ENV` | `local` (`production` in `Dockerfile` / `build_offline_app`) | Runtime environment tier; `local` enables `/_dev/*` sandbox routes and fails closed if AWS Lambda or `SSM_PARAMETER_PREFIX` is detected |
| `DATABASE_URL` | `sqlite+aiosqlite:///./.local_dev.db` | Runtime DB URL (`dev.py up` configures `postgresql+asyncpg://...` on `127.0.0.1:54329`; `postgresql://` and `sslmode=require` normalized for `asyncpg`) |
| `DATABASE_URL_UNPOOLED` | `""` | Direct Postgres URL preferred for `alembic upgrade head` |
| `ISSUER` | `https://auth.stephenmccray.com` | OIDC issuer and portal base URL (`dev.py up` sets `http://127.0.0.1:<port>`) |
| `COOKIE_SECURE` | `false` (`true` on Lambda) | Marks session & CSRF cookies `Secure` |
| `CORS_ORIGINS` | `["http://localhost:3000","https://movies.stephenmccray.com"]` | JSON list or comma-separated allowed browser origins |
| `USE_NULL_POOL` | `false` (`true` on Lambda) | Uses SQLAlchemy `NullPool` for pooled serverless Postgres |
| `ALLOW_PASSWORD_AUTH` | `true` | Set `false` to disable password signup/login/set/reset (Google-only mode) |
| `ALLOWED_EMAILS` | `[]` | Optional comma-separated/JSON allowlist restricting permitted emails |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` | `""` | Google OAuth 2.0 Web Client credentials |
| `GOOGLE_AUTH_URL`, `GOOGLE_TOKEN_URL`, `GOOGLE_TOKENINFO_URL` | Google production endpoints | Overridable Google OAuth/tokeninfo URLs (pointed at `/_dev/google/*` in local sandbox mode) |
| `ED25519_SIGNING_KEYS_JSON` | Dev ephemeral | JSON keyring (`{"active_kid": "...", "keys": {"...": "<pkcs8-pem>"}}`; persisted in `.local/dev-keys.json` by `dev.py up`) |
| `ADMIN_API_KEY` | `""` | Constant-time `X-Admin-Key` secret for admin APIs and `/admin` console (`dev-admin-key` in local sandbox) |
| `SES_SOURCE_EMAIL` | `""` | Enables `SESEmailSender` for password reset links (`FileMailboxEmailSender` in `local`, `InMemoryEmailSender` otherwise) |
| `DEV_MAILBOX_DIR` | `.local/mailbox` | Directory where `FileMailboxEmailSender` writes local email JSON/HTML artifacts when `APP_ENV=local` |
| `DEV_WEBHOOK_DISPATCH_INTERVAL_SECONDS` | `1.0` | Background auto-dispatch polling interval for outbound webhooks when `APP_ENV=local` |
| `AWS_REGION` | `us-east-1` | Region for SSM and SES clients |

---

## CI/CD, Operations & Supply-Chain Security

- **Containerized Serverless Deploy (`deploy.yml`)**: Thin caller to SHA-pinned `srmccray/platform-ci` (`ADR-0023`) with path-scoped (`dorny/paths-filter`) rollouts so docs-only merges skip AWS rollout completely. Builds ARM64 Lambda container images with `--provenance=false` and `--require-hashes`, scans with Trivy (`CRITICAL`, `--ignore-unfixed`), runs PostgreSQL 16 Alembic round-trips, promotes the Lambda `live` alias, invalidates CloudFront, and runs `/healthz?check_db=true` smoke checks with **automatic rollback**.
- **Shared Platform CDK & CI Guardrails (`ADR-0023`, `ADR-0024`)**: `IdentityServiceStack` composes SHA-pinned `@srmccray/platform-cdk` factories with TLS-only `PortalBucket` and `ApiMonitoring` policies, while CI guardrails, hooks, and reusable workflows run via dev-only SHA-pinned `srmccray/platform-ci`.
- **Continuous Canary & Docs (`canary.yml`, `deploy-pages.yml`)**: Probes live production every 6 hours and publishes Diataxis docs + `openapi.json` to GitHub Pages.
- **Immutable Pinning & Periodic Updates (`ADR-0020`)**: Exact pins in `pyproject.toml` and `infra/package.json`, committed `uv.lock` (including `ruff`, `mypy`, `pip-audit`) and `infra/package-lock.json`, `infra/.npmrc` (`ignore-scripts=true`), zero unpinned `uvx` calls, 40-char GitHub Action commit SHAs, `@sha256:` Docker digests, and automated bot PRs disabled (`open-pull-requests-limit: 0`) in favor of monthly read-only `dependency-audit.yml` enforcing a `>= 7 day` release-age cooldown.
- **Engineering Constitution & Specs**: See [AGENTS.md](AGENTS.md), [API Reference](docs/reference/api-endpoints.md), and [docs/index.md](docs/index.md).
