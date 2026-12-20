---
title: "Admin Operations Console, Audit Search & Webhook DLQ Runbook"
bounded_context: "audit"
quadrant: "how-to"
status: "Accepted"
governing_prd: "PRD-0005"
governing_story: "US-0017"
---

# Admin Operations Console & Webhook DLQ Runbook

Operate day-two security triage, webhook delivery retries, user containment, and OIDC client management via the Hosted Portal `/admin` console or the `X-Admin-Key`-protected HTTP APIs.

## 1. Access the Hosted `/admin` Console

1. Navigate to `https://auth.stephenmccray.com/admin`.
2. Enter the operator `X-Admin-Key` (stored strictly in browser `sessionStorage`; never `localStorage`, cookies, or hardcoded constants).
3. Click **Lock Console** (or close the tab) when finished to purge the key from `sessionStorage`.

## 2. Search Audit Events & Verify Hash-Chain Integrity

```bash
curl -H "X-Admin-Key: $ADMIN_KEY" \
  "https://auth.stephenmccray.com/v1/audit-events?subject_id=<id>&order=desc&limit=50"

curl -H "X-Admin-Key: $ADMIN_KEY" \
  "https://auth.stephenmccray.com/v1/audit-events/verify"
```

Supported filters: `event_type`, `actor_id`, `subject_id`, `since`, `until`, `order` (`asc` or `desc`), `limit`, and `offset`.

## 3. Replay Failed Webhook Outbox Deliveries (DLQ)

```bash
curl -H "X-Admin-Key: $ADMIN_KEY" \
  "https://auth.stephenmccray.com/v1/admin/webhooks/outbox?status=failed"

curl -X POST -H "X-Admin-Key: $ADMIN_KEY" \
  "https://auth.stephenmccray.com/v1/admin/webhooks/outbox/<outbox-id>/replay"

curl -X POST -H "X-Admin-Key: $ADMIN_KEY" \
  "https://auth.stephenmccray.com/v1/admin/webhooks/dispatch"
```

> **Local Sandbox Tip**: When running `scripts/dev.py up` (`APP_ENV=local`), outbound webhooks auto-dispatch in the background (`DEV_WEBHOOK_DISPATCH_INTERVAL_SECONDS=1.0`) to `/_dev/webhooks/echo` and can be inspected with `uv run python scripts/dev.py webhooks tail --json`.

## 4. Contain Users & Revoke Active Sessions

```bash
curl -H "X-Admin-Key: $ADMIN_KEY" \
  "https://auth.stephenmccray.com/v1/admin/users?search=alice"

curl -X PATCH -H "X-Admin-Key: $ADMIN_KEY" -H "Content-Type: application/json" \
  -d '{"is_active": false}' \
  "https://auth.stephenmccray.com/v1/admin/users/<user-id>"

curl -X POST -H "X-Admin-Key: $ADMIN_KEY" \
  "https://auth.stephenmccray.com/v1/admin/users/<user-id>/revoke-sessions"
```

Disabling a user immediately revokes active sessions and blocks password login, refresh token exchange, and `/oauth/authorize` until re-enabled (using the existing `users.is_active` column—no migration needed).

## Specifications & Traceability
- **Governing PRD**: [PRD-0005](../../project/product/shipped/prd-0005-container-lambda-integration-kit-and-admin-ops.md)
- **User Story**: [US-0017](../../project/user_stories/accepted/us-0017-admin-ops-console-dlq-replay-and-ed25519-key-rotation.md)
