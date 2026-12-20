---
id: '0071'
title: identity-client Offline Testing Kit
status: Complete
dependencies: []
governing_adrs:
- ADR-0003
- ADR-0006
- ADR-0007
- ADR-0009
- ADR-0011
- ADR-0020
- ADR-0022
governing_prds:
- PRD-0009
governing_stories:
- US-0029
target_bc: sdk
---

# TASK-0071: identity-client Offline Testing Kit

## Summary
Add `identity_client.testing` (`LocalIssuer`, `mint_token`, in-memory JWKS client for `JWTVerifier`, `sign_webhook`, pytest fixtures) using only existing dependencies; migrate `examples/reference-app` tests to it. Bump `packages/identity-client/pyproject.toml` (and package `__version__` if exported) from `0.2.0` to `0.3.0` per human approval recorded in `ADR-0022`, refresh only the workspace `identity-client` entry in `uv.lock` (`uv lock --offline`, zero third-party dependency upgrades), and verify `uv build --package identity-client` produces `0.3.0` wheel/sdist artifacts.

## Definition of Done (Blackbox Frontdoor TDD)
1. `packages/identity-client` builds cleanly at `0.3.0` (`uv build --package identity-client`) with zero third-party dependency upgrades in `uv.lock`.
2. Verifier accepts local-issuer tokens and rejects expired/wrong-audience/wrong-key tokens.
3. Webhook signer round-trips with `verify_webhook_signature`.
4. Reference-app tests pass with network disabled.
5. `uv run spec-ops health`, `uv run pytest`, and `uv lock --check` pass; every file stays below 400 lines.

## Acceptance Criteria

```gherkin
Scenario: Offline verification
  Given a LocalIssuer and verifier with in-memory JWKS
  When a minted token is presented
  Then the route returns 200 with no network access
```

## Hypothesis Invariant Properties
- For any claims, mint -> verify returns the same claims; tampered tokens never verify.

## Mutation Testing Scope
- `packages/identity-client/src/identity_client/testing` (>= 80% mutant kill).
