# Claude Code Operating Guidelines — identity-service

Welcome to **identity-service**, managed via **SpecOps** (Project Management as Code).
Specifications, user stories, tasks, and architectural decisions are version-locked in git under `docs/project/`.

## Non-Negotiable Hard Invariants
1. **File Length Limit (<500 lines)**:
   - Source files over ~500 lines are strictly forbidden. Decompose large files into focused, single-responsibility modules.
   - Run `uv run spec-ops health` (warns proactively at >=400 lines). Governed by ADR-0002.
2. **Blackbox Frontdoor Verification**:
   - Tests must exercise observable outcomes strictly through public frontdoors (CLI commands, public module entry points, domain models) without private backdoor mocking or state manipulation. Governed by ADR-0003.
3. **Strict Backlog Isolation**:
   - Feature branches must NEVER modify files in `docs/project/backlog/` directly. Backlog status transitions are synchronized upon integration into `main`. Governed by ADR-0005.
4. **UV Workspace Package Management**:
   - Always run commands via `uv run` (`uv run pytest`, `uv run spec-ops ...`). Never invoke bare `pip` or create ad-hoc virtual environments.
5. **Specification as Code (PMaC)**:
   - Requirements, personas, stories, ADRs, and tasks live under `docs/project/`. Governed by ADR-0001.

- **Executable BDD Scenarios (ADR-0006)**: Acceptance tests execute Gherkin scenarios via `pytest-bdd` through public frontdoors without mock backdoors.
- **Domain-Driven Design (ADR-0007)**: Code is segmented into explicit bounded contexts with pure domain models isolated from infrastructure.
- **Property Testing & Mutation (ADR-0009)**: Generative property tests (`@given`) verify domain invariants; domain modules target >=80% mutation kill score.

## Essential Commands
- **Health Check**: `uv run spec-ops health`
- **Run Tests**: `uv run pytest`
- **Backlog Curation**: `uv run spec-ops curate`
- **Worker Execution**: `uv run spec-ops worker`
- **Visualizer**: `uv run spec-ops visualizer --serve`
- **Dependency & Lockfile Check**: `uv lock --check`

## Definition of Ready (DoR) & Definition of Done (DoD)
- Tasks in `docs/project/backlog/refined/` must meet DoR before development begins.
- Before completing any task, ensure:
  1. `uv lock --check` passes cleanly.
  2. `uv run spec-ops health` and `uv run spec-ops health --architecture` report 0 violations and `PRIORITY.md` is synchronized.
  3. `uv run platform-ci invariants --all`, `uv run platform-ci supply-chain`, and `uv run platform-ci specops-guard --check-graph` pass with 0 errors.
  4. `uv run ruff check src tests scripts packages alembic examples` and `uv run mypy src packages/identity-client/src scripts` pass.
  5. `uv run pytest` and `node --test portal/tests/*.test.mjs infra/tests/stack.test.mjs` pass 100%.
  6. Commits follow conventional commits with `SpecOps-Task: TASK-XXXX` git trailers.

Consult `AGENTS.md` for the full system constitution and definition of done.
