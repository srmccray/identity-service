---
id: '0032'
title: Workspace Upstream Enterprise OIDC Federation
status: Complete
dependencies:
- TASK-0011
- TASK-0014
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0007
- ADR-0012
- ADR-0014
- ADR-0015
governing_prds:
- PRD-0002
governing_stories:
- US-0009
target_bc: authn
---

# TASK-0032: Workspace Upstream Enterprise OIDC Federation

## Summary
Implement per-workspace upstream OIDC SSO federation in `src/authn/` using the federation config table from `0008_authn_m2m_and_federation`: `POST /v1/workspaces/{workspace_id}/federation/oidc` (owner/admin only), login initiation returning the upstream authorization URL with Postgres-backed `state`/`nonce`, and Authorization Code callback validating upstream discovery + JWKS-signed `id_token` claims before provisioning/mapping the user into the configured workspace role.

## Definition of Done (Blackbox Frontdoor TDD)
1. Configuring upstream OIDC stores issuer, client ID, client secret reference/encrypted value (never returned in GET responses), default role, and optional verified email domain restriction.
2. Callback validates Postgres-bound single-use `state` and `nonce`, verifies upstream `id_token` signature via JWKS (`httpx.MockTransport` in tests), rejects mismatched `iss`/`aud`/`nonce`/unverified email with `401 Unauthorized`.
3. Valid logins map authenticated principals cleanly into the target workspace membership and append an audit event without leaking secrets.
4. Verified via `pytest-bdd` scenarios for `US-0009` and Hypothesis claim/domain-mapping invariants (`<400` lines target per file).

## Acceptance Criteria

```gherkin
Scenario: Federate workspace login via an upstream enterprise OIDC identity provider
  Given a workspace configures an upstream OIDC provider at POST "/v1/workspaces/{workspace_id}/federation/oidc"
  When a user completes the upstream OIDC Authorization Code callback with a verified ID token
  Then the user is authenticated and mapped into the workspace membership cleanly
```

## Hypothesis Invariant Properties
- `@given(...)`: Email-domain restriction matching is case-insensitive and never maps an email from an unapproved domain or subdomain spoofing pattern (e.g., `evil-acme.com` vs `acme.com`).

## Mutation Testing Scope
- `src/authn/federation.py` upstream claim verifier, `state`/`nonce` check, and domain matcher (`>=80%` mutant kill target under `mutmut`).
