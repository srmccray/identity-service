---
title: "Overlapping Ed25519 Key Rotation & Client Seeding Runbook"
bounded_context: "authn"
quadrant: "how-to"
status: "Accepted"
governing_prd: "PRD-0005"
governing_story: "US-0016, US-0017"
---

# Overlapping `Ed25519` Key Rotation & Client Seeding

## 1. Rotate `Ed25519` Signing Keys Zero-Downtime

Use `scripts/rotate_signing_key.py` to promote a new `active_kid` while retaining previous public keys in `/.well-known/jwks.json` so in-flight tokens and edge caches remain valid:

```bash
# 1. Preview redacted keyring change (no private key material printed)
uv run python scripts/rotate_signing_key.py \
  --ssm-param /identity-service/prod/ED25519_SIGNING_KEYS_JSON \
  --new-kid kid-prod-2 \
  --dry-run

# 2. Apply rotation to SSM Parameter Store (SecureString)
uv run python scripts/rotate_signing_key.py \
  --ssm-param /identity-service/prod/ED25519_SIGNING_KEYS_JSON \
  --new-kid kid-prod-2 \
  --apply

# 3. After CloudFront JWKS TTL + max JWT lifetime (e.g., >1 hour), prune retired key
uv run python scripts/rotate_signing_key.py \
  --ssm-param /identity-service/prod/ED25519_SIGNING_KEYS_JSON \
  --prune-kid kid-prod-1 \
  --apply
```

Safety guards refuse to prune `active_kid`, unknown kids, or the last remaining key. Local JSON files are supported via `--file <path>`.

## 2. Declaratively Seed OIDC Clients

```bash
uv run python scripts/seed_clients.py \
  --config config/clients.movie-ranking.json \
  --base-url https://auth.stephenmccray.com \
  --dry-run
```

Re-run with `--apply` (with `IDENTITY_ADMIN_API_KEY` set) for idempotent creates and updates.

> **Local Sandbox Tip**: During local development with `scripts/dev.py up`, keys are persisted automatically in `.local/dev_signing_keys.json` and clients are seeded from `config/dev-seed.json` (re-apply anytime with `uv run python scripts/dev.py seed`). See [Local Sandbox in 5 Minutes](../../tutorials/02-local-sandbox-in-5-minutes.md).

## Specifications & Traceability
- **Governing PRD**: [PRD-0005](../../project/product/shipped/prd-0005-container-lambda-integration-kit-and-admin-ops.md)
- **User Stories**: [US-0016](../../project/user_stories/accepted/us-0016-downstream-integration-kit-client-seeding-and-playwright-e2e.md), [US-0017](../../project/user_stories/accepted/us-0017-admin-ops-console-dlq-replay-and-ed25519-key-rotation.md)
