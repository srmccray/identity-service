---
id: '0043'
title: Milestone 3 Diataxis Docs and Full E2E/BDD Capstone
status: Complete
dependencies:
- TASK-0035
- TASK-0038
- TASK-0041
- TASK-0042
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0011
- ADR-0012
- ADR-0017
- ADR-0018
governing_prds:
- PRD-0005
governing_stories:
- US-0015
- US-0016
- US-0017
target_bc: core
---

# TASK-0043: Milestone 3 Diataxis Docs and Full E2E/BDD Capstone

## Summary
Author and update Diataxis documentation covering all Milestone 3 capabilities—downstream app integration (`movie-ranking` v2 quickstart using `scripts/seed_clients.py`, `identity-client` `0.2.0`, and `examples/reference-app/`), Hosted `/admin` Operations Console & `Ed25519` key rotation runbook, and AWS Lambda Container Image / ECR deployment & cutover operations—and verify end-to-end `pytest-bdd` acceptance coverage for `US-0015`–`US-0017`, clean `scripts/build_docs.py` output, and full SpecOps health/security/link parity.

## Definition of Done (Blackbox Frontdoor TDD)
1. Diataxis guides under `docs/how-to/` and `docs/reference/` cover:
   - Downstream app integration & `movie-ranking` v2 quickstart (`scripts/seed_clients.py`, `identity-client` `0.2.0`, `examples/reference-app/`).
   - Admin Operations Console (`/admin`), webhook DLQ replay, user containment, and `Ed25519` key rotation runbook (`scripts/rotate_signing_key.py`).
   - Lambda Container Images (`Dockerfile`, ECR repository, zero-downtime cutover, rollback, Node 24 CI, GitHub Pages docs).
2. `pytest-bdd` feature files and step tests cover all scenarios in `US-0015`, `US-0016`, and `US-0017` cleanly.
3. `uv run python scripts/build_docs.py`, `uv run spec-ops health --security`, `scripts/ci_invariants.py --file-limits --numbering --registries --links`, `uvx ruff check`, `uv run pytest`, and all `portal/tests/*.test.mjs` pass cleanly.

## Acceptance Criteria

```gherkin
Scenario: Build Diataxis static docs and OpenAPI reference for GitHub Pages without requiring spec-ops CLI on the runner
  Given the repository documentation under "docs/" and the self-contained docs build script
  When the GitHub Pages build executes on a runner without a pre-installed "spec-ops" binary
  Then the static site output directory contains rendered HTML pages for Diataxis guides and "openapi.json"
  And ".github/workflows/deploy-pages.yml" uploads and publishes the built site cleanly

Scenario: Manage OIDC clients via admin CRUD APIs and seed clients idempotently with scripts/seed_clients.py
  Given an authenticated operator with header "X-Admin-Key" and a client manifest JSON containing "movie-ranking"
  When the operator lists, updates, or deletes clients via "/v1/admin/clients" or runs "scripts/seed_clients.py" in "--dry-run" and "--apply" modes
  Then "--dry-run" previews planned creates and updates without mutating state
  And repeated "--apply" runs produce identical client state with audit events recorded and zero duplicate clients

Scenario: Rotate Ed25519 signing keys with overlapping verification and safely prune retired keys via CLI
  Given an existing keyring JSON payload with active key "kid-prod-1"
  When an operator runs "scripts/rotate_signing_key.py" with "--new-kid kid-prod-2" in "--dry-run" and "--apply" modes, and later attempts to prune keys with "--prune-kid"
  Then rotation activates "kid-prod-2" while keeping "kid-prod-1" in the JWKS keyring for overlapping verification
  And pruning refuses to remove the active key or leave fewer than one key in the keyring
```

## Hypothesis Invariant Properties
- Documentation build and `ci_invariants.py --links` verify zero broken relative Markdown links across `docs/`.

## Mutation Testing Scope
- Capstone verification executes full blackbox, BDD, Hypothesis, Node, and docs build suites; individual module mutation targets remain governed by `TASK-0035`–`TASK-0041`.
