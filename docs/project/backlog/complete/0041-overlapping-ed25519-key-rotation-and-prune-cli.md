---
id: '0041'
title: Overlapping Ed25519 Key Rotation and Pruning CLI
status: Complete
dependencies:
- TASK-0005
- TASK-0018
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0012
- ADR-0014
- ADR-0015
governing_prds:
- PRD-0005
governing_stories:
- US-0017
target_bc: authn
---

# TASK-0041: Overlapping `Ed25519` Key Rotation and Pruning CLI

## Summary
Create `scripts/rotate_signing_key.py` mirroring the dry-run/apply and dependency-injected SSM writer conventions of `scripts/bootstrap_ssm.py`. Support `--new-kid <kid>` to generate a fresh `Ed25519` private key, promote it as `active_kid`, and retain previous keys in the keyring JSON for zero-downtime overlapping verification across CloudFront JWKS cache and active JWT lifetimes. Support `--prune-kid <kid>` to safely retire old keys while refusing to prune `active_kid`, unknown keys, or leave fewer than one key. Support both AWS SSM Parameter Store (`SecureString`) and local JSON file targets, always redacting private key material from preview output.

## Definition of Done (Blackbox Frontdoor TDD)
1. `scripts/rotate_signing_key.py` supports `--dry-run` (default, redacted preview) and `--apply` against either SSM (`--ssm-param`) or a JSON file (`--file`).
2. Rotation with `--new-kid` preserves prior keys so tokens signed before rotation remain verifiable via `Ed25519Keyring.verify_token(...)` and `public_jwks()`.
3. Pruning with `--prune-kid` rejects pruning `active_kid`, missing kids, or the last remaining key with a clear non-zero error.
4. No private key material is ever printed in `--dry-run` or summary stdout.
5. Unit, Hypothesis, and BDD tests pass cleanly (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Rotate Ed25519 signing keys with overlapping verification and safely prune retired keys via CLI
  Given an existing keyring JSON payload with active key "kid-prod-1"
  When an operator runs "scripts/rotate_signing_key.py" with "--new-kid kid-prod-2" in "--dry-run" and "--apply" modes, and later attempts to prune keys with "--prune-kid"
  Then rotation activates "kid-prod-2" while keeping "kid-prod-1" in the JWKS keyring for overlapping verification
  And pruning refuses to remove the active key or leave fewer than one key in the keyring
```

## Hypothesis Invariant Properties
- Keyring conservation invariant: rotating with a fresh `kid` strictly increases key count by 1 and preserves every prior public key in `public_jwks()`.
- Safety invariant: `--prune-kid` never yields an empty keyring and never removes `active_kid`.
- Redaction invariant: formatted preview output never contains private PEM headers or raw key bytes.

## Mutation Testing Scope
- Target pure keyring rotation/pruning/redaction functions in `scripts/rotate_signing_key.py` for >=80% mutant kill score under `mutmut`.
