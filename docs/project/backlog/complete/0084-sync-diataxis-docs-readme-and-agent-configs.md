---
id: '0084'
title: "Sync Diataxis docs, operating manual, README, and agent configs after platform extractions"
status: Complete
prs:
  - '#62'
created: 2026-12-24
target_bc: infra
dependencies:
  - TASK-0078
  - TASK-0079
  - TASK-0082
governing_adrs:
  - ADR-0021
  - ADR-0023
  - ADR-0024
governing_prds:
  - PRD-0008
  - PRD-0010
  - PRD-0011
governing_stories:
  - US-0025
  - US-0032
  - US-0033
  - US-0034
---

# TASK-0084: Sync Diataxis docs, operating manual, README, and agent configs after platform extractions

## Summary
Reconcile stale commands, bounded-context tables, draft stubs, traceability links, and agent preflight checklists across `docs/`, `README.md`, `infra/README.md`, `CLAUDE.md`, `GEMINI.md`, and `.cursorrules` following the `src/composition/`, `platform-ci`, and `platform-cdk` extractions.

## Problem Statement & Context
- `docs/operating-manual.md` (lines 25 and 145) still instructs running deleted `uv run python scripts/ci_invariants.py --file-limits --numbering --registries --links --supply-chain` instead of `uv run platform-ci invariants --all && uv run platform-ci supply-chain`.
- `README.md` still lists `FastAPI app (create_app)` under `src/core/`, omits the `src/composition/` bounded context extracted in Milestone 4 (`ADR-0021`), and omits `@srmccray/platform-cdk` / `platform-ci` from the architecture overview.
- `docs/explanation/infra/architecture.md` remains a `status: "Draft"` stub referencing nonexistent `US-0071`, `infra/README.md` is a 3-line Milestone 1 stub, and `docs/reference/infra/index.md` + `docs/how-to/infra/index.md` omit Milestone 6/7 traceability (`ADR-0023`, `ADR-0024`, `PRD-0010`, `PRD-0011`, `US-0032`–`US-0034`) while still listing `scripts/package_lambda.sh`.
- `CLAUDE.md`, `GEMINI.md`, and `.cursorrules` omit `platform-ci invariants --all`, `platform-ci supply-chain`, `ruff`, `mypy`, and Node tests from their preflight checklists.

## Acceptance Criteria
```gherkin
Scenario: Documentation and agent configuration reflect current composition, platform-ci, and platform-cdk architecture
  Given docs/operating-manual.md, README.md, infra/README.md, Diataxis infra docs, and agent rule files are updated
  When Devon runs uv run platform-ci invariants --all and uv run platform-ci build-docs
  Then zero references to deleted scripts remain in active documentation, all relative links resolve, and the static docs site builds cleanly
```

## Generative Property Invariants & Mutation Testing Scope
- **Invariant**: Every relative Markdown link across `docs/` resolves on disk (`platform-ci invariants --links`), zero active docs outside `docs/project/` reference retired `scripts/*.py` or `scripts/package_lambda.sh`, and `platform-ci build-docs` renders all quadrants and `openapi.json` without error.
- **Mutation Scope**: n/a (Diataxis documentation and agent configuration sync).

## Definition of Done
1. `docs/operating-manual.md`, `CLAUDE.md`, `GEMINI.md`, and `.cursorrules` match `AGENTS.md` and `specops.toml` preflight commands (`platform-ci invariants --all`, `platform-ci supply-chain`, `ruff`, `mypy`, Node tests).
2. `README.md`, `infra/README.md`, `docs/explanation/infra/architecture.md`, `docs/reference/infra/index.md`, and `docs/how-to/infra/index.md` accurately document `src/composition/`, `@srmccray/platform-cdk`, and `platform-ci`, with complete `ADR-0023`/`ADR-0024` and `PRD-0010`/`PRD-0011` traceability and no `scripts/package_lambda.sh` row.
3. `uv run platform-ci invariants --all`, `uv run platform-ci specops-guard --check-graph`, and `uv run platform-ci build-docs --docs-dir docs --out /tmp/site` succeed with zero errors.
