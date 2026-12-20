---
title: "Hosted Portal Workspace Switcher, MFA & Passkeys Reference"
bounded_context: "portal"
quadrant: "reference"
status: "Accepted"
governing_prd: "PRD-0002"
governing_story: "US-0007, US-0009"
---

# Hosted Portal Milestone 2 Views (`portal`)

All Hosted Portal views operate strictly via `httpOnly` session cookies + `X-CSRF-Token` double-submit, XSS-safe DOM escaping (`escapeHtml`), and zero `localStorage`/`sessionStorage` token persistence.

- **`/workspaces`** (`portal/assets/views/workspaces.js`): Context switcher (`Personal Account` + joined workspaces), workspace creation, member listing/removal, invitation creation, and `?invite=<token>` acceptance card.
- **`/account`** (`portal/assets/views/account.js`): Compact workspace switcher link plus **Security (MFA & Passkeys)** enrollment/management controls.
- **`/login`** (`portal/assets/views/login.js`): Optional **Sign in with Passkey** button and automatic redirect to `/mfa-challenge` when `POST /v1/auth/login` returns `mfa_required: true`.
- **`/mfa-challenge`** (`portal/assets/views/mfa.js`): TOTP or single-use recovery code step-up view that resumes the OIDC PKCE redirect cleanly on verification.
- **`/admin`** (`portal/assets/views/admin.js`): Operator console for audit search, hash-chain verification, webhook DLQ replay, user enable/disable & session kill-switch, and OIDC client management (`X-Admin-Key` stored strictly in `sessionStorage`).

## Verification
- `node --test portal/tests/*.test.mjs` (covers core portal, Milestone 2 workspace/MFA, and `/admin` console).
