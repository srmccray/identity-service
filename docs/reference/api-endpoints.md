---
title: "Complete HTTP API, Auth Headers, JWT Claims & Error Reference"
bounded_context: "core"
quadrant: "reference"
status: "Accepted"
governing_prd: "PRD-0005"
governing_story: "US-0001, US-0002, US-0007, US-0008, US-0009, US-0017"
---

# Complete HTTP API Reference

Authoritative overview of all 75 live routes served by `https://auth.stephenmccray.com`. Download the machine-readable OpenAPI 3.1 schema at `https://auth.stephenmccray.com/openapi.json` (or generate offline via `uv run python scripts/export_openapi.py --out openapi.json`).

---

## Authentication Mechanisms

| Header / Cookie | Used By | Notes |
|---|---|---|
| `Authorization: Bearer <jwt>` | Resource APIs, `/v1/users/me*`, `/v1/workspaces*`, `/v1/service-accounts*`, `/oauth/userinfo` | `Ed25519` (`EdDSA`) access token verified offline against `/.well-known/jwks.json` |
| `portal_session` (`httpOnly` cookie) + `X-CSRF-Token` | Hosted Portal browser SPA | Unsafe methods (`POST`, `PUT`, `PATCH`, `DELETE`) require double-submit `X-CSRF-Token` matching the `csrf_token` cookie |
| `X-Admin-Key: <key>` | `/v1/admin/*`, `/v1/audit-events*` | Verified in constant time against `ADMIN_API_KEY`; never exposed to user JWTs |
| `X-Identity-Signature: t=<unix>,v1=<hex>` | Downstream webhook receivers | `HMAC-SHA256(signing_secret, "<t>.<raw_body>")` with `300s` replay window |

---

## JWT Access Token Claims (`EdDSA`)

| Claim | Type | Description |
|---|---|---|
| `iss` | `string` | `https://auth.stephenmccray.com` |
| `sub` | `string` | Stable global user UUID (or service account ID for M2M tokens) |
| `aud` | `string \| string[]` | Client / relying-party ID (e.g., `movie-ranking-web`) |
| `exp` | `int` | Unix expiration timestamp (short-lived, default `900s`) |
| `jti` | `string` | Unique token identifier |
| `email` | `string \| null` | User email (omitted/null on M2M tokens) |
| `amr` | `string[]` | Auth methods used: `pwd`, `google`, `otp`, `hwk`, `m2m`, `sso` |
| `scopes` | `string[]` | Granted OAuth/M2M scopes |
| `roles` | `string[]` | Global/app roles |
| `ws_id`, `workspace_id` | `string \| null` | Active workspace UUID (present on workspace-scoped tokens) |
| `ws_role` | `string \| null` | Active workspace role (`owner`, `admin`, `editor`, `viewer`, or custom) |
| `perms` | `string[]` | Sorted effective `resource:action` permissions (supports `resource:*`, `*:*`) |

---

## Error Format & Correlation

Errors follow **RFC 7807 Problem Details** (`application/problem+json`) containing `type`, `title`, `status`, `detail`, and `instance`. Every response includes an `X-Request-ID` header matching structured JSON logs.

### Throttled Auth Routes (API Gateway HTTP API)

Default stage limit is `100 req/s` (`200` burst). Stricter per-route limits apply to:
- `POST /v1/auth/login` (`5/s`, burst `10`)
- `POST /v1/auth/password-reset/request` (`2/s`, burst `5`)
- `POST /oauth/token` (`10/s`, burst `20`)
- `GET /v1/auth/google/login` & `GET /v1/auth/google/callback` (`5/s`, burst `10`)

---

## Endpoint Catalog

### System & OIDC Discovery
| Method | Path | Auth | Summary |
|---|---|---|---|
| `GET` | `/healthz` | Public | Liveness probe; append `?check_db=true` for PostgreSQL/SSM readiness |
| `GET` | `/.well-known/openid-configuration` | Public (Edge-cached) | OIDC Discovery metadata |
| `GET` | `/.well-known/jwks.json` | Public (Edge-cached) | Active & overlapping `Ed25519` public signing keys |
| `GET` | `/v1/oidc/clients/{client_id}` | Public | Hosted Portal branding metadata (`display_name`, `accent_color`, `logo_url`) |

### OIDC Core & Browser Auth
| Method | Path | Auth | Summary |
|---|---|---|---|
| `GET` | `/oauth/authorize` | Portal cookie | Authorization Code + `S256` PKCE & silent SSO (`prompt=none`) |
| `POST` | `/oauth/token` | PKCE / Refresh / Client | Exchanges `authorization_code`, rotating `refresh_token`, or `client_credentials` |
| `GET` | `/oauth/userinfo` | Bearer | Returns OIDC profile claims for authenticated user |
| `GET` | `/v1/auth/config` | Public | Reports `password_auth_enabled` and `google_auth_enabled` flags |
| `POST` | `/v1/auth/login` | Public | Email/password login (`mfa_required: true` when TOTP is enrolled) |
| `POST` | `/v1/auth/logout` | Cookie / Bearer | Ends current session and clears cookies |
| `GET` | `/v1/auth/google/login` | Public | Starts Google OAuth sign-in flow |
| `GET` | `/v1/auth/google/link` | Portal cookie | Starts browser-session-bound Google account linking |
| `GET` | `/v1/auth/google/callback` | OAuth state | Completes Google login or linking callback |

### Global Identity & Sessions
| Method | Path | Auth | Summary |
|---|---|---|---|
| `POST` | `/v1/users` | Public | Register a new global user account (Argon2id) |
| `GET` | `/v1/users/me` | Bearer / Cookie | Fetch profile and linked identities |
| `POST` | `/v1/users/me/password` | Bearer / Cookie | Set initial password or change password (revokes sessions) |
| `DELETE` | `/v1/users/me` | Bearer / Cookie | Delete account, emit audit event & signed `user.deleted` webhook |
| `DELETE` | `/v1/users/me/identities/{provider}` | Bearer / Cookie | Unlink external login (blocks sole-factor lockout) |
| `POST` | `/v1/auth/password-reset/request` | Public | Non-enumerating password reset request (`202 Accepted`) |
| `POST` | `/v1/auth/password-reset/confirm` | Public | Single-use password reset confirmation |
| `GET` | `/v1/users/me/sessions` | Bearer / Cookie | List active device sessions |
| `DELETE` | `/v1/users/me/sessions/{session_id}` | Bearer / Cookie | Revoke a single session |
| `POST` | `/v1/users/me/sessions/revoke-others` | Bearer / Cookie | Revoke all other sessions |

### MFA (TOTP) & WebAuthn Passkeys
| Method | Path | Auth | Summary |
|---|---|---|---|
| `GET` | `/v1/auth/mfa/status` | Bearer / Cookie | Check TOTP status and remaining recovery codes |
| `POST` | `/v1/auth/mfa/totp/enroll` | Bearer / Cookie | Begin RFC 6238 TOTP enrollment |
| `POST` | `/v1/auth/mfa/totp/confirm` | Bearer / Cookie | Confirm enrollment; returns 8 one-time recovery codes |
| `POST` | `/v1/auth/mfa/totp/verify` | Challenge / Bearer | Complete login step-up or verify TOTP/recovery code (`amr: ["otp"]`) |
| `DELETE` | `/v1/auth/mfa/totp` | Bearer / Cookie | Disable TOTP and purge recovery codes |
| `GET` | `/v1/auth/passkeys` | Bearer / Cookie | List registered WebAuthn passkeys |
| `POST` | `/v1/auth/passkeys/register/options` | Bearer / Cookie | Generate WebAuthn registration options |
| `POST` | `/v1/auth/passkeys/register/verify` | Bearer / Cookie | Verify and store new passkey credential |
| `POST` | `/v1/auth/passkeys/authenticate/options` | Public | Generate WebAuthn authentication challenge |
| `POST` | `/v1/auth/passkeys/authenticate/verify` | Public | Verify assertion and issue session/token (`amr: ["hwk"]`) |
| `DELETE` | `/v1/auth/passkeys/{credential_row_id}` | Bearer / Cookie | Remove a registered passkey |

### Workspaces, RBAC & Enterprise Federation
| Method | Path | Auth | Summary |
|---|---|---|---|
| `GET` / `POST` | `/v1/workspaces` | Bearer / Cookie | List joined workspaces or create a new workspace |
| `GET` | `/v1/workspaces/{workspace_id}/members` | Member | List workspace members |
| `PATCH` / `DELETE` | `/v1/workspaces/{workspace_id}/members/{member_user_id}` | Owner / Admin | Update role or remove member |
| `GET` / `POST` | `/v1/workspaces/{workspace_id}/invitations` | Owner / Admin | List or create single-use hashed invitations |
| `DELETE` | `/v1/workspaces/{workspace_id}/invitations/{invitation_id}` | Owner / Admin | Revoke a pending invitation |
| `POST` | `/v1/workspaces/invitations/accept` | Bearer / Cookie | Accept invitation token and join workspace |
| `GET` / `POST` | `/v1/workspaces/{workspace_id}/roles` | Member / Admin | List or create custom `resource:action` roles |
| `POST` | `/v1/workspaces/{workspace_id}/members/{member_user_id}/roles` | Owner / Admin | Assign role binding to a workspace member |
| `POST` | `/v1/auth/workspace-token` | Bearer / Cookie | Mint workspace-scoped `EdDSA` token (`ws_id`, `ws_role`, `perms`) |
| `POST` | `/v1/authz/evaluate` | Bearer / Admin | Evaluate default-deny RBAC policy |
| `GET` / `POST` | `/v1/workspaces/{workspace_id}/federation/oidc` | Owner / Admin | List or configure upstream enterprise OIDC IdP |
| `GET` | `/v1/workspaces/{workspace_id}/federation/oidc/{provider_id}/login` | Public | Initiate enterprise SSO redirect |
| `GET` | `/v1/workspaces/{workspace_id}/federation/oidc/{provider_id}/callback` | OAuth state | Validate upstream JWKS ID token & `allowed_domains` |

### M2M Service Accounts & API Keys
| Method | Path | Auth | Summary |
|---|---|---|---|
| `GET` / `POST` | `/v1/service-accounts` | Bearer / Cookie | List or create scoped M2M service accounts |
| `GET` / `POST` | `/v1/service-accounts/{service_account_id}/api-keys` | Bearer / Cookie | List or issue rotatable `ids_live_*` API keys |
| `DELETE` | `/v1/service-accounts/{service_account_id}/api-keys/{key_id}` | Bearer / Cookie | Immediately revoke an API key |
| `POST` | `/v1/auth/m2m/token` | API key | Exchange API key for scope-subset `EdDSA` token (`amr: ["m2m"]`) |

### Admin, Migrations, Audit & Webhooks (`X-Admin-Key`)
| Method | Path | Auth | Summary |
|---|---|---|---|
| `GET` / `POST` | `/v1/admin/clients` | `X-Admin-Key` | List or register OIDC clients |
| `PATCH` / `DELETE` | `/v1/admin/clients/{client_id}` | `X-Admin-Key` | Update or remove OIDC clients |
| `POST` | `/v1/admin/migrations/users` | `X-Admin-Key` | Idempotent v1 bulk user import preserving UUIDs & `bcrypt` hashes |
| `GET` | `/v1/admin/users` | `X-Admin-Key` | Search users by email substring / `is_active` |
| `PATCH` | `/v1/admin/users/{user_id}` | `X-Admin-Key` | Enable/disable account (revokes sessions on disable) |
| `POST` | `/v1/admin/users/{user_id}/revoke-sessions` | `X-Admin-Key` | Emergency session revocation kill-switch |
| `GET` | `/v1/audit-events` | `X-Admin-Key` | Filtered paginated security audit log query |
| `GET` | `/v1/audit-events/verify` | `X-Admin-Key` | Verify SHA-256 hash-chain integrity |
| `GET` / `POST` | `/v1/admin/webhooks` | `X-Admin-Key` | List or register HMAC-signed webhook endpoints |
| `PATCH` / `DELETE` | `/v1/admin/webhooks/{endpoint_id}` | `X-Admin-Key` | Update or delete webhook endpoints |
| `GET` | `/v1/admin/webhooks/outbox` | `X-Admin-Key` | List pending/delivered/failed outbox rows |
| `POST` | `/v1/admin/webhooks/outbox/{outbox_id}/replay` | `X-Admin-Key` | Re-queue failed DLQ delivery preserving `event_id` |
| `POST` | `/v1/admin/webhooks/dispatch` | `X-Admin-Key` | Trigger pending webhook deliveries |

> **Webhook Lifecycle Events**: `POST /v1/users/me/password` and `PATCH /v1/admin/users/{user_id}` emit `user.updated` outbox events alongside `user.deleted` on account deletion.
>
> **Local Sandbox Endpoints (`/_dev/*`)**: Mounted only when `APP_ENV=local` (`404` and omitted from production `openapi.json`). See [Devkit Reference](devkit/index.md).
