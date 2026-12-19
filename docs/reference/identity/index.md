---
title: "Identity & User Lifecycle Technical Reference"
bounded_context: "identity"
quadrant: "reference"
status: "Accepted"
governing_prd: "PRD-0001"
governing_story: "US-0001"
---

# Identity & User Lifecycle Technical Reference (`identity`)

Authoritative reference for global user accounts, Argon2id + legacy `bcrypt` password verification, self-service password management, `movie-ranking` v1 migration, and account deletion.

## Public & Admin Endpoints
- `POST /v1/users` — Register a global personal account (`201 Created`, `409 Conflict` on duplicate normalized email). Hashes passwords with Argon2id and never returns `password_hash`.
- `GET /v1/users/me` — Fetch authenticated user profile (`id`, `email`, `email_verified`, `has_password`, `linked_identities`). Accepts `Authorization: Bearer` or `portal_session` cookie.
- `POST /v1/users/me/password` — Set an initial password when `has_password == false` (e.g., Google-born accounts) or change password (requires valid `current_password` and revokes active sessions).
- `POST /v1/auth/password-reset/request` — Non-enumerating (`202 Accepted`) password reset token issuance (SHA-256 hashed in PostgreSQL, 30-minute TTL, delivered via `EmailSender`).
- `POST /v1/auth/password-reset/confirm` — Single-use reset confirmation (`200 OK`; `400 Bad Request` on expired, invalid, or replayed tokens).
- `DELETE /v1/users/me` — Deletes credentials and linked identities, revokes all sessions, appends `user.deleted` audit event, and enqueues an `HMAC-SHA256`-signed `user.deleted` webhook (`204 No Content`).
- `POST /v1/admin/migrations/users` — Admin (`X-Admin-Key`) idempotent bulk import preserving `movie-ranking` v1 `UUID`s, `$2a$/$2b$` `bcrypt` hashes (upgraded to Argon2id on first login), and `google_id` bindings.

## Specifications & Traceability
- **Governing PRD**: [PRD-0001](../../project/product/accepted/prd-0001-core-identity-oidc-hosted-portal-and-sdk.md)
- **User Story**: [US-0001](../../project/user_stories/accepted/us-0001-global-user-registration-password-lifecycle-and-migration.md)
