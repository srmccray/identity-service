# ADR-0014: Asymmetric EdDSA (`Ed25519`) JWKS Signing and Argon2id Hashing with Transparent Bcrypt Upgrade

## Status
Accepted

## Context
`movie-ranking` v1 used `python-jose` (unmaintained upstream) to sign 24-hour symmetric `HS256` JWTs with a shared `SECRET_KEY`, queried PostgreSQL (`SELECT * FROM users`) on every authenticated request, and hashed passwords with `bcrypt` (cost 12). Downstream services cannot verify `HS256` tokens without possessing the signing secret, and migrating existing `movie-ranking` v1 users must preserve their existing `UUID`s and passwords without forcing a mass password reset.

## Decision
We standardize on **Asymmetric EdDSA (`Ed25519`) JWTs + Argon2id with Legacy Bcrypt Upgrade**:
1. Access and ID tokens are signed with asymmetric `EdDSA` (`Ed25519`) keys via `PyJWT` + `cryptography`, tagged with a `kid` header and published via `GET /.well-known/jwks.json` supporting overlapping active/retiring keys for zero-downtime key rotation.
2. Access tokens are short-lived (5–15 minutes) and paired with Postgres-backed single-use rotating refresh tokens organized into session families (replay of a rotated token revokes the entire session family).
3. Downstream services verify access tokens offline via cached JWKS using the `identity-client` FastAPI SDK (`CurrentPrincipal`), requiring zero database queries per API request.
4. New and changed passwords use **Argon2id** (`argon2-cffi`). Imported legacy `$2a$`/`$2b$` `bcrypt` hashes from `movie-ranking` v1 are accepted during login and transparently re-hashed to Argon2id upon first successful verification.

## Consequences
- **Positive**: Eliminates shared symmetric secrets and per-request user DB queries in `movie-ranking` v2; provides real session revocation; migrates v1 users with zero password-reset friction and intact `UUID` (`sub`) foreign references.
- **Negative**: Requires stateful refresh-token persistence in PostgreSQL and signing-key lifecycle management via AWS SSM Parameter Store.
