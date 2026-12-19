---
title: "AWS CDK Serverless Infrastructure How-To Guides"
bounded_context: "infra"
quadrant: "how-to"
status: "Accepted"
governing_prd: "PRD-0001"
governing_story: "US-0006"
---

# AWS CDK Serverless Infrastructure (`infra/`)

Deploy `auth.stephenmccray.com` on AWS CloudFront, S3 (OAC), HTTP API Gateway, and ARM64 Python 3.13 Lambda (`FastAPI + Mangum`) with PostgreSQL and AWS SSM Parameter Store secrets.

## 1. Provision SSM `SecureString` Secrets

Never embed credentials in Lambda environment variables or CDK templates (ADR-0015). Store runtime secrets under `/identity-service/prod/`:

- `/identity-service/prod/DATABASE_URL` (`postgresql+asyncpg://...`)
- `/identity-service/prod/ADMIN_API_KEY`
- `/identity-service/prod/ED25519_SIGNING_KEYS_JSON` (`{"active_kid": "...", "keys": {"...": "<pem>"}}`)
- `/identity-service/prod/GOOGLE_CLIENT_ID`
- `/identity-service/prod/GOOGLE_CLIENT_SECRET`
- `/identity-service/prod/GOOGLE_REDIRECT_URI` (`https://auth.stephenmccray.com/v1/auth/google/callback`)

## 2. Synthesize & Deploy CDK Stack

```bash
cd infra
npm install
npm run test     # Runs node --test tests/stack.test.mjs
npm run synth    # Writes CloudFormation template to infra/.cdk.out/
npm run deploy   # Deploys IdentityServiceStack in us-east-1
```

## 3. Rotate `Ed25519` Signing Keys Zero-Downtime

1. Generate a new `Ed25519` PKCS#8 private key and add it to `ED25519_SIGNING_KEYS_JSON` alongside the previous key while updating `active_kid` to the new `kid`.
2. Update `/identity-service/prod/ED25519_SIGNING_KEYS_JSON` in SSM Parameter Store.
3. Downstream `identity-client` services automatically refresh `/.well-known/jwks.json` on seeing the new `kid` while existing tokens signed by the retiring `kid` remain valid until expiry.

## Specifications & Traceability
- **Governing PRD**: [PRD-0001](../../project/product/accepted/prd-0001-core-identity-oidc-hosted-portal-and-sdk.md)
- **User Story**: [US-0006](../../project/user_stories/accepted/us-0006-hash-chained-audit-webhook-outbox-and-serverless-cdk.md)
