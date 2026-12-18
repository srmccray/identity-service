# ADR-0016: Global User Identity, Optional Workspaces/Groups, and Signed Lifecycle Webhooks

## Status
Accepted

## Context
Consumer applications like `movie-ranking` v2 require frictionless personal sign-up without forcing users to create an enterprise organization first, yet also benefit from shared multi-user spaces (e.g., Household Watchlists or Movie Clubs) and cross-application SSO. Additionally, removing the `users` table from `movie-ranking` v2 eliminates local SQL `ON DELETE CASCADE` when an account is deleted in `identity-service`.

## Decision
We separate **Global User Identity, Registered Client Applications, and Optional Workspaces**:
1. **Global User Principals (`identity`)**: A user account (`sub` UUID, email, profile, linked social identities) is global across the platform, enabling immediate personal use and single sign-on across any registered OAuth client application (`aud`).
2. **Optional Workspaces & Scoped RBAC (`tenants`, `authz`)**: Users may optionally create or join shared workspaces/groups (e.g., Household, Movie Club, or B2B Tenant) with workspace-scoped roles (`owner`, `admin`, `editor`, `viewer`, or custom `resource:action` bindings) alongside app-level roles (e.g., `platform:admin`).
3. **Signed Lifecycle Webhooks (`audit`, `sdk`)**: Account lifecycle mutations (`user.deleted`, `user.updated`, `workspace.member_removed`) write to a Postgres transactional outbox and deliver `HMAC-SHA256`-signed webhook payloads (verifiable via `identity_client.webhooks`) so downstream apps like `movie-ranking` v2 deterministically purge or anonymize user-owned domain records (`rankings`, `watches`).

## Consequences
- **Positive**: Zero onboarding friction for B2C apps like `movie-ranking` v2 while natively supporting collaborative groups, B2B workspaces, multi-app SSO, and GDPR/account-deletion data hygiene across decoupled databases.
- **Negative**: Downstream resource servers must expose an idempotent webhook receiver (or poll lifecycle events) rather than relying on intra-database foreign-key cascades.
