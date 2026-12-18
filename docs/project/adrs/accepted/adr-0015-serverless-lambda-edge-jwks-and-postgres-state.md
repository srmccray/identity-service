# ADR-0015: Stateless Serverless AWS Lambda Execution, Edge-Cached JWKS, and Postgres-Backed Auth State

## Status
Accepted

## Context
To maintain near-zero monthly infrastructure costs matching `movie-ranking`, `identity-service` deploys onto AWS CloudFront, S3 (OAC), API Gateway HTTP API, and ARM64 Python 3.13 Lambda (`FastAPI + Mangum` with `lifespan="off"`), backed by an isolated `identity` database/schema on PostgreSQL and secrets in AWS SSM Parameter Store. Lambda containers are ephemeral, concurrent, and lose any in-memory process state across invocations.

## Decision
We enforce **Stateless Compute and Serverless-First Persistence**:
1. Zero auth state is kept solely in process memory: OAuth authorization codes, PKCE challenges, upstream social `state` nonces, rotating refresh-token families, password-reset tokens, and lockout counters are persisted in PostgreSQL via async SQLAlchemy 2.0 (`asyncpg` with Lambda-safe `NullPool` configuration) and Alembic migrations.
2. CloudFront serves `portal/` static assets from private S3 (OAC), edge-caches `/.well-known/openid-configuration` and `/.well-known/jwks.json` (`Cache-Control: public, max-age=300, stale-while-revalidate=3600`) so downstream token verifiers rarely invoke Lambda, and routes `/v1/*` and `/oauth/*` uncached to API Gateway HTTP API.
3. Runtime secrets (database URL, `Ed25519` signing keys, Google OAuth credentials, webhook signing keys) load once per cold start from AWS SSM Parameter Store (`SecureString` under `/identity-service/<stage>/`), with environment variable overrides for local Docker/test parity.
4. Every HTTP response emits `X-Request-ID` correlated to structured JSON logs and deterministic offline OpenAPI schema export (`openapi.json`).

## Consequences
- **Positive**: Near-$0 idle cost on AWS; horizontal Lambda concurrency safety with zero sticky-session failures; ~5ms edge latency for JWKS discovery across all apps.
- **Negative**: Prohibits background in-process asyncio tasks after HTTP responses return (transactional outbox or inline/scheduled delivery must be used for webhooks and emails) and requires bounding Lambda concurrency to PostgreSQL `max_connections`.
