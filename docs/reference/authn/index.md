---
title: "MFA, Passkeys, M2M API Keys & Workspace OIDC Federation"
bounded_context: "authn"
quadrant: "reference"
status: "Accepted"
governing_prd: "PRD-0002"
governing_story: "US-0009"
---

# Authentication Reference (`authn`) — Milestone 2

## RFC 6238 TOTP MFA (`src/authn/totp.py`)
- `GET /v1/auth/mfa/status` — TOTP status & remaining recovery codes.
- `POST /v1/auth/mfa/totp/enroll` — returns base32 `secret` and `otpauth://` URI.
- `POST /v1/auth/mfa/totp/confirm` — verifies initial code, enables MFA, returns 8 single-use recovery codes once.
- `POST /v1/auth/mfa/totp/verify` — completes login step-up (`mfa_challenge_token`) or authenticated check; propagates `amr` (`"otp"`), rejects replayed time-steps with `401`.
- `DELETE /v1/auth/mfa/totp` — disables TOTP and removes recovery codes.

## FIDO2 / WebAuthn Passkeys (`src/authn/passkey_service.py`)
- `GET /v1/auth/passkeys`, `DELETE /v1/auth/passkeys/{id}`
- `POST /v1/auth/passkeys/register/options` & `/register/verify`
- `POST /v1/auth/passkeys/authenticate/options` & `/authenticate/verify` — verifies origin, RP ID, single-use Postgres challenge, and monotonic `sign_count`; emits `amr: ["hwk"]`.

## M2M Service Accounts & Rotatable API Keys (`src/authn/service_accounts.py`)
- `POST/GET /v1/service-accounts`
- `POST/GET /v1/service-accounts/{id}/api-keys` — emits `ids_live_<prefix>_<secret>` once; stored as prefix + SHA-256 hash.
- `DELETE /v1/service-accounts/{id}/api-keys/{key_id}` — instant revocation (`401`).
- `POST /v1/auth/m2m/token` & `POST /oauth/token` (`grant_type=client_credentials`) — strict scope-subset enforcement.

## Workspace Upstream OIDC Federation (`src/authn/federation.py`)
- `POST/GET /v1/workspaces/{workspace_id}/federation/oidc` (`client_secret` never returned in GET).
- `GET /v1/workspaces/{workspace_id}/federation/oidc/{provider_id}/login`
- `GET /v1/workspaces/{workspace_id}/federation/oidc/{provider_id}/callback` — validates `state`, `nonce`, upstream JWKS `id_token`, and exact `allowed_domains` anti-spoofing match.

## Specifications & Traceability
- **Governing PRD**: [PRD-0002](../../project/product/accepted/prd-0002-workspaces-rbac-passkeys-mfa-and-m2m.md)
- **User Story**: [US-0009](../../project/user_stories/accepted/us-0009-passkeys-totp-mfa-m2m-keys-and-oidc-federation.md)
