---
name: worker
description: Execute the next ready backlog task or a specified task in an isolated git worktree with strict backlog isolation and preflight verification. Triggered by /worker.
---

# Autonomous Backlog Worker Execution

Execute backlog tasks inside isolated git worktrees (`.worktrees/<task-id>`) ensuring zero merge collisions across concurrent streams and verifying observable contracts strictly through public frontdoors.

## Execution Procedure

### Step 1: Dispatch Worker
Run the SpecOps worker engine:
```bash
uv run spec-ops worker
```
Or target a specific task canonical ID:
```bash
uv run spec-ops worker --task TASK-XXXX
```
For dry-run inspection without invoking agent sub-processes:
```bash
uv run spec-ops worker --dry-run
```

### Step 2: Verify Invariants During Task Execution
When working inside a task worktree:
1. **File Length Limit**: Ensure all new or modified files remain strictly <500 lines.
2. **Strict Backlog Isolation**: Never modify `docs/project/backlog/` directly on feature branches. Backlog status transitions are synchronized upon integration into `main`.
3. **Blackbox Frontdoor Testing**: Write tests exercising observable contracts via public CLI commands, APIs, and domain models without private backdoor mocks.
4. **Preflight Verification**: Ensure all preflight checks pass before completion:
   ```bash
   uv run spec-ops health
   uv run pytest
   uv lock --check
   ```
