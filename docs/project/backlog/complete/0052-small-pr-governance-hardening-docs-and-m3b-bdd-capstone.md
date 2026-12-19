---
id: '0052'
title: Small-PR Governance, Hardening Diataxis Docs, and M3b BDD Capstone
status: Complete
dependencies:
- TASK-0046
- TASK-0048
- TASK-0049
- TASK-0050
- TASK-0051
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0009
- ADR-0011
- ADR-0012
- ADR-0019
governing_prds:
- PRD-0006
governing_stories:
- US-0018
- US-0019
- US-0020
target_bc: core
---

# TASK-0052: Small-PR Governance, Hardening Diataxis Docs & M3b BDD Capstone

## Summary
Codify the small-PR and isolated-infra cutover process in `AGENTS.md` (1 PR per track; isolate `infra/**` runtime cutovers from feature code for rapid rollback and clean CI triage), update Diataxis docs (`docs/how-to/infra/index.md`, `docs/reference/infra/index.md`) for all Milestone 3b guardrails (DB/SSM smoke checks, path-scoped deploys, `cdk diff`/IAM simulation, staging stack, `mypy`, `mutmut`, `pip-audit`, `cdk-nag`, CVE scan, Dependabot, synthetic canary), and add `pytest-bdd` coverage (`tests/milestone3b.feature` + `tests/test_bdd_milestone3b.py`) for `US-0018`–`US-0020`.

## Definition of Done (Blackbox Frontdoor TDD)
1. `AGENTS.md` documents the small-PR and isolated-infra cutover rule cleanly without violating existing invariants.
2. Diataxis docs cover every Milestone 3b script, workflow, and security gate cleanly with zero broken links.
3. `tests/milestone3b.feature` and `tests/test_bdd_milestone3b.py` verify `US-0018`, `US-0019`, and `US-0020` via public frontdoors.
4. Full preflight passes cleanly: `uv lock --check`, `uv run spec-ops health --security`, `scripts/ci_invariants.py --file-limits --numbering --registries --links`, `ruff`, `mypy`, `pytest`, Node tests, CDK synth/assertions/`cdk-nag`, and `scripts/build_docs.py`.

## Acceptance Criteria

```gherkin
Scenario: Codify small-PR isolated-infra cutover rules in AGENTS.md and Diataxis documentation with BDD coverage
  Given "AGENTS.md", Diataxis docs under "docs/", and "pytest-bdd" scenarios for Milestone 3b
  When governance rules and acceptance tests are inspected and executed
  Then isolated infra cutovers and small single-track PR guidance are documented
  And all Milestone 3b BDD scenarios pass cleanly
```

## Hypothesis Invariant Properties
- `ci_invariants.py --links` verifies zero broken relative Markdown links across `docs/project/`.

## Mutation Testing Scope
- Capstone verification runs full blackbox, BDD, Hypothesis, typing, and mutation suites; individual module mutation targets governed by `TASK-0044`, `TASK-0046`, and `TASK-0048`.
