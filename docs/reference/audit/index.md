---
title: "Audit, Webhook DLQ & Admin Operations API Reference"
bounded_context: "audit"
quadrant: "reference"
status: "Accepted"
governing_prd: "PRD-0005"
governing_story: "US-0017"
---

# Audit, Webhook DLQ & Admin Operations Reference

All endpoints below require the `X-Admin-Key` header verified in constant time against `ADMIN_API_KEY`.

| Method & Path | Purpose |
|---|---|
| `GET /v1/audit-events` | Paginated audit query (`event_type`, `actor_id`, `subject_id`, `since`, `until`, `order=asc\|desc`). |
| `GET /v1/audit-events/verify` | Verify SHA-256 hash-chain integrity across all audit events. |
| `POST /v1/admin/webhooks` | Register webhook endpoint (returns `signing_secret` once). |
| `GET /v1/admin/webhooks` | List webhook endpoints (secrets redacted). |
| `PATCH /v1/admin/webhooks/{endpoint_id}` | Update URL, subscribed `event_types`, or `is_active`. |
| `DELETE /v1/admin/webhooks/{endpoint_id}` | Delete webhook endpoint and its queued outbox rows. |
| `GET /v1/admin/webhooks/outbox` | Filter outbox deliveries by `status` (`pending\|delivered\|failed`) or `endpoint_id`. |
| `POST /v1/admin/webhooks/outbox/{outbox_id}/replay` | Reset a `failed` DLQ entry back to `pending` preserving `event_id` and payload. |
| `POST /v1/admin/webhooks/dispatch` | Deliver pending outbox entries with HMAC-SHA256 signatures. |
| `GET /v1/admin/users` | Search users by email substring and `is_active` (never exposes `password_hash`). |
| `PATCH /v1/admin/users/{user_id}` | Disable/re-enable account via `users.is_active` (revokes sessions on disable). |
| `POST /v1/admin/users/{user_id}/revoke-sessions` | Emergency kill-switch revoking all portal and refresh sessions. |
| `GET /v1/admin/clients` | List registered OIDC clients. |
| `POST /v1/admin/clients` | Register a new OIDC client. |
| `PATCH /v1/admin/clients/{client_id}` | Update OIDC client display name, redirect URIs, scopes, branding. |
| `DELETE /v1/admin/clients/{client_id}` | Remove an OIDC client with audit event. |
