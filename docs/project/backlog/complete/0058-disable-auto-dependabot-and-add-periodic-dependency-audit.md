---
id: '0058'
title: Disable Auto-PR Dependabot and Add Periodic Dependency Audit Workflow
status: Complete
dependencies:
- TASK-0049
- TASK-0053
- TASK-0054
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
- US-0023
target_bc: infra
---

# TASK-0058: Disable Auto-PR Dependabot and Add Periodic Dependency Audit Workflow

## Summary
Replace noisy automated bot version-bump PRs with a periodic, read-only human-review report:
1. Update `.github/dependabot.yml` to set `open-pull-requests-limit: 0` across every ecosystem (`github-actions`, `uv`, `npm`, `docker`), disabling automated version-bump PRs while keeping passive GitHub Security Alerts active.
2. Create `scripts/dependency_audit.py` computing the `>= 7 day` release-age cooldown cutoff date (`--cooldown-days`, default `7`), summarizing `pip-audit` and `npm audit` findings, and printing exact manual review commands (`uv lock --exclude-newer ...`, `npm update`).
3. Add `.github/workflows/dependency-audit.yml` (monthly cron + `workflow_dispatch`, read-only `permissions: { contents: read }`) running the audit report cleanly.
4. Update `tests/test_supply_chain_gates.py` and `tests/test_bdd_milestone3b.py` to match the updated `dependabot.yml` contract.

## Definition of Done (Blackbox Frontdoor TDD)
1. `.github/dependabot.yml` sets `open-pull-requests-limit: 0` on all 4 ecosystems.
2. `scripts/dependency_audit.py` enforces `--cooldown-days >= 7` by default and formats deterministic JSON/text reports.
3. `.github/workflows/dependency-audit.yml` runs read-only with SHA-pinned Actions on a monthly schedule and supports `workflow_dispatch`.
4. Unit + Hypothesis property tests pass cleanly.

## Acceptance Criteria

```gherkin
Scenario: Disable automated Dependabot version-bump PRs while keeping passive security alerts enabled
  Given ".github/dependabot.yml"
  When each configured package ecosystem is inspected
  Then every ecosystem sets "open-pull-requests-limit: 0" so no automatic version-bump PRs are opened

Scenario: Run a scheduled read-only dependency audit workflow enforcing a 7-day release-age cooldown
  Given ".github/workflows/dependency-audit.yml" and "scripts/dependency_audit.py"
  When the audit script computes the release-age cutoff and evaluates outdated or vulnerable packages
  Then the workflow runs read-only on a monthly schedule and supports manual dispatch
  And the report enforces at least a 7-day cooldown window before recommending non-emergency upgrades
```

## Hypothesis Invariant Properties
- For any reference UTC date and `cooldown_days >= 7`, `compute_cooldown_cutoff()` returns a timestamp strictly at least 7 full days earlier.

## Mutation Testing Scope
- Target module: `scripts/dependency_audit.py` (target `>=80%` mutant kill score under `mutmut`).
