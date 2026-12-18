---
name: health
description: Audit codebase invariants, file length limits (<500 lines), proactive refactoring warnings, and backlog synchronization. Triggered by /health.
---

# Codebase Invariant Health Check

Inspect repository health against non-negotiable hard invariants and operational SDLC guardrails governed by ADR-0001, ADR-0002, and ADR-0005.

## Execution Procedure

### Step 1: Run Health Inspection
Execute the SpecOps health verification CLI command:
```bash
uv run spec-ops health
```

### Step 2: Evaluate Results
1. **File Length Limit (<500 lines)**:
   - Zero production or test files may exceed 500 lines. Decompose oversized files into modular single-responsibility units.
2. **Proactive Refactoring Warnings (>=400 lines)**:
   - Identify modules approaching the threshold and plan JIT decomposition before hard invariants are breached.
3. **Backlog State & Buffer Readiness**:
   - Check completed, refined, and proposed counts. Alert if ready buffer is under-buffered (<6 tasks).
4. **PRIORITY.md Synchronization**:
   - Verify that `docs/project/backlog/PRIORITY.md` is strictly synchronized with disk state in `complete/`, `refined/`, and `proposed/`.
