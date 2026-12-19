# identity-service

Serverless OIDC identity provider, hosted authentication portal (`auth.stephenmccray.com`), Google social linking, tamper-evident audit logging, and FastAPI client SDK built on AWS Lambda, API Gateway HTTP API, CloudFront + S3, and Neon PostgreSQL.

---

## Architecture & Bounded Contexts

The repository follows Domain-Driven Design (DDD) with hexagonal ports/adapters and is managed as a UV workspace:

| Module / Directory | Responsibility |
|---|---|
| `src/core/` | Settings (env-first + AWS SSM overlay), async SQLAlchemy 2.0 + `NullPool` DB wiring, RFC 7807 Problem Details, request-ID JSON logging, access policy, FastAPI frontdoor (`create_app`) |
| `src/identity/` | Global users, Argon2id + transparent legacy `bcrypt` migration, password lifecycle, SES email port, self-service deletion |
| `src/authn/` | `Ed25519` (`EdDSA`) JWKS keyring & `kid` rotation, OIDC Discovery, Authorization Code + `S256` PKCE, rotating single-use refresh session families, Google OAuth login/linking |
| `src/audit/` | Hash-chained SHA-256 security audit trail (`/v1/audit-events/verify`) and transactional webhook outbox (`user.deleted`) |
| `portal/` | Zero-dependency ES-module Hosted Login & Account Portal (`/login`, `/register`, `/forgot-password`, `/reset-password`, `/account`) |
| `packages/identity-client/` | Installable FastAPI SDK (`CurrentPrincipal` zero-DB EdDSA JWT verification + HMAC-SHA256 webhook verification) |
| `infra/` | AWS CDK v2 TypeScript stack (CloudFront + S3 OAC + edge-cached `/.well-known/*`, HTTP API throttling, ARM64 Python 3.13 Lambda, Route 53 + ACM TLS, CloudWatch alarms) |
| `docs/` | Diataxis documentation (`tutorials/`, `how-to/`, `reference/`, `explanation/`) and SpecOps PMaC artifacts (`docs/project/`) |

---

## Key Endpoints

| Endpoint | Purpose |
|---|---|
| `GET /.well-known/openid-configuration` | Edge-cacheable OIDC Discovery document |
| `GET /.well-known/jwks.json` | Public `Ed25519` JWKS keys (`use: "sig"`, `alg: "EdDSA"`) |
| `GET /oauth/authorize`, `POST /oauth/token`, `GET /oauth/userinfo` | OIDC Authorization Code + `S256` PKCE, silent SSO (`prompt=none`), and rotating refresh tokens |
| `GET /v1/auth/config` | Public auth capability flags (`password_auth_enabled`, `google_auth_enabled`) |
| `GET /v1/auth/google/login`, `/link`, `/callback` | Google OAuth sign-in and browser-session-bound account linking |
| `POST /v1/users`, `POST /v1/auth/login`, `/v1/users/me/*` | User registration, password lifecycle, active sessions, and account deletion (when password auth is enabled) |
| `GET /v1/audit-events`, `GET /v1/audit-events/verify` | Admin-key-protected audit log query and cryptographic chain verification |
| `GET /healthz?check_db=true` | Service and Neon PostgreSQL readiness probe |

---

## Local Development

Prerequisites: Python 3.13+, [`uv`](https://docs.astral.sh/uv/), and Node.js 22+ (for portal and CDK tests).

```bash
# Install root + workspace dependencies cleanly
uv sync --locked

# Apply Alembic migrations (uses DATABASE_URL_UNPOOLED / DATABASE_URL in .env.local if linked to Neon, or SQLite locally)
uv run alembic upgrade head

# Start API + Hosted Portal locally at http://127.0.0.1:8000
uv run uvicorn core.app:app --app-dir src --reload
```

### Verification Suites

```bash
uv run pytest                                                    # Unit, frontdoor, Hypothesis properties & pytest-bdd
node --test portal/tests/portal.test.mjs infra/tests/stack.test.mjs  # Portal SPA & CDK construct checks
uv lock --check                                                  # Lockfile integrity
uv run python scripts/export_openapi.py --out /tmp/openapi.json  # Deterministic offline OpenAPI export
```

---

## Runtime Configuration & Access Controls

`Settings` (`src/core/config.py`) loads `.env`, `.env.local` (Neon CLI output), environment variables, and AWS SSM Parameter Store (`SSM_PARAMETER_PREFIX=/identity-service/prod/`):

| Variable / SSM Parameter | Default | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite+aiosqlite:///./.local_dev.db` | Runtime DB URL (`postgresql://` & Neon `sslmode=require` auto-normalized for `asyncpg`) |
| `DATABASE_URL_UNPOOLED` | `""` | Preferred direct Postgres URL for `alembic upgrade head` migrations |
| `ISSUER` | `https://auth.stephenmccray.com` | OIDC issuer and portal base URL |
| `ALLOW_PASSWORD_AUTH` | `true` | Set to `false` to disable email/password signup, login, set/change, and reset (Google-only mode) |
| `ALLOWED_EMAILS` | `[]` | Optional comma-separated or JSON list restricting which email addresses may register or sign in |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` | `""` | Google OAuth 2.0 Web Client credentials |
| `ED25519_SIGNING_KEYS_JSON` | Dev ephemeral | JSON keyring (`{"active_kid": "...", "keys": {"...": "<pkcs8-pem>"}}`) |
| `ADMIN_API_KEY` | `""` | Admin credential (`X-Admin-Key`) for OAuth client registration, v1 migrations, audit, and webhooks |
| `SES_SOURCE_EMAIL` | `""` | Enables `SESEmailSender` for password reset links when set (otherwise `InMemoryEmailSender`) |

---

## Downstream FastAPI Integration (`identity-client`)

Install the workspace client package in downstream services (zero DB queries per request; caches `/.well-known/jwks.json` with single-flight `kid` rotation refresh):

```python
from fastapi import Depends, FastAPI
from identity_client import IdentityClientConfig, Principal, create_principal_dependency

app = FastAPI()
CurrentPrincipal = create_principal_dependency(
    IdentityClientConfig(
        issuer="https://auth.stephenmccray.com",
        audience="movie-ranking-web",
    )
)

@app.get("/me")
async def read_me(principal: Principal = Depends(CurrentPrincipal)) -> dict:
    return {"sub": principal.sub, "email": principal.email, "amr": principal.amr}
```

See [docs/how-to/sdk/index.md](docs/how-to/sdk/index.md) for webhook signature verification (`verify_webhook_signature`) and client registration details.

---

## Deployment & CI/CD

- **CI Workflows (`.github/workflows/`):**
  - `ci.yml` runs lockfile integrity, artifact numbering, `<500`-line file limits (`scripts/ci_invariants.py`), and `pytest` on PRs and pushes to `main`.
  - `deploy.yml` verifies tests, `package_lambda.sh --check`, and OpenAPI export, then assumes AWS IAM via GitHub OIDC to run `cdk deploy`, `alembic upgrade head`, S3 portal sync, offline ARM64 Lambda packaging, CloudFront invalidation, and live `/healthz` + `/.well-known/jwks.json` smoke checks.
- **Full Go-Live & SSM Bootstrap Runbook:** [docs/how-to/infra/index.md](docs/how-to/infra/index.md) (`scripts/bootstrap_ssm.py --dry-run`).
- **Engineering Constitution & Invariants:** [AGENTS.md](AGENTS.md).
