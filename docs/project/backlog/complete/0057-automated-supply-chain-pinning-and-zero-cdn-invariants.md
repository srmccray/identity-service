---
id: '0057'
title: Automated Supply-Chain Pinning and Zero-CDN Portal Invariants
status: Complete
dependencies:
- TASK-0053
- TASK-0054
- TASK-0055
- TASK-0056
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0009
- ADR-0011
- ADR-0012
- ADR-0020
governing_prds:
- PRD-0007
governing_stories:
- US-0022
target_bc: core
---

# TASK-0057: Automated Supply-Chain Pinning and Zero-CDN Portal Invariants

## Summary
Prevent regressions permanently by encoding pinning rules directly into CI and git hooks:
1. Add `--supply-chain` verification in `scripts/ci_invariants.py` (decomposed into `scripts/supply_chain_invariants.py` to keep both files strictly `<320` lines) checking:
   - All GitHub Actions `uses:` entries use 40-char commit SHAs and no `version: "latest"`.
   - All Docker images in `Dockerfile` and `.github/workflows/*.yml` include `@sha256:` digests.
   - `infra/package.json` uses exact pins only, `infra/package-lock.json` exists, and `infra/.npmrc` contains `ignore-scripts=true`.
   - Zero unpinned `uvx` invocations in `.github/workflows/`, `scripts/hooks/`, and `specops.toml`.
   - Zero external CDN `<script src="https://...">` or `<link href="https://...">` tags in `portal/`.
2. Wire `--supply-chain` into `.github/workflows/ci.yml` and `scripts/hooks/pre-push`.
3. Add Hypothesis property tests (`@given`) in `tests/test_supply_chain_invariants.py`.

## Definition of Done (Blackbox Frontdoor TDD)
1. `uv run python scripts/ci_invariants.py --supply-chain` exits 0 on the hardened repo and catches synthetic violations in temp dirs.
2. Both `scripts/ci_invariants.py` and `scripts/supply_chain_invariants.py` stay strictly `<320` lines.
3. Hypothesis property tests pass and `mutmut` score on `scripts/supply_chain_invariants.py` targets `>=80%`.

## Acceptance Criteria

```gherkin
Scenario: Enforce supply-chain pinning and zero external portal CDN invariants automatically in CI
  Given "scripts/ci_invariants.py" and "portal/"
  When the supply-chain invariant check executes
  Then it flags floating Action tags, mutable Docker images, range pins in "infra/package.json", unpinned "uvx", and external CDN scripts in "portal/"
```

## Hypothesis Invariant Properties
- Randomized action tags, semver ranges (`^`, `~`, `>=`, `*`), Docker tags, and CDN URLs always trigger invariant violations; valid 40-char SHAs, `@sha256:` digests, and exact pins always pass.

## Mutation Testing Scope
- Target module: `scripts/supply_chain_invariants.py` (target `>=80%` mutant kill score under `mutmut`).
