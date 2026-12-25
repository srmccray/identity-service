---
id: '0080'
title: "Isolate git-hook tests from the host repository's GIT_DIR"
status: Complete
prs:
  - '#53'
created: 2026-12-24
target_bc: core
dependencies: []
governing_adrs:
  - ADR-0023
governing_prds:
  - PRD-0010
governing_stories:
  - US-0032
---

# TASK-0080: Isolate git-hook tests from the host repository's GIT_DIR

## Summary
`tests/test_git_hooks.py` builds temporary repositories with `git init` / `git -C <tmp>` but inherits the caller's environment. When the suite runs inside a git hook, such as the `pre-push` hook pushing from a `spec-ops` worktree, git exports `GIT_DIR` and related variables. The temp-repo commands then act on the **real** repository instead.

Observed 2026-12-24 while pushing from `.worktrees/refine-m7`:
- The real `.git/config` got `core.bare=true`, which broke every git command in the main checkout, plus placeholder `user.name`/`user.email` values.
- `feat/test-branch` was created in the real repository. A copy from 2026-12-20 suggests this has happened before.
- 3 tests failed (`test_install_hooks_installs_and_verifies_temp_repo`, `test_pre_commit_blocks_invalid_shell_syntax`, `test_pre_commit_blocks_backlog_edit_on_feature_branch`).

The config was restored by hand. Pushing from the main checkout avoids the problem.

## Problem Statement & Context
Reproduce with `GIT_DIR=$(git rev-parse --git-dir) uv run pytest tests/test_git_hooks.py`: 3 tests fail, and the host config is modified. Fix by running every test subprocess with an environment stripped of `GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE`, `GIT_COMMON_DIR` and `GIT_OBJECT_DIRECTORY`, for example in a shared helper or an autouse `monkeypatch.delenv` fixture. Then delete the stray `feat/test-branch`. platform-ci has a related task to clear these variables in the generated hooks themselves; this one makes identity's tests safe whatever the hooks do.

## Acceptance Criteria
```gherkin
Scenario: Hook tests never touch the host repository
  Given GIT_DIR points at the host repository, as it does inside a pre-push hook run from a worktree
  When the git-hook test suite runs
  Then all tests pass and the host repository's config, branches, and hooks are byte-for-byte unchanged
```

## Generative Property Invariants & Mutation Testing Scope
- **Invariant**: For any inherited `GIT_*` environment mapping (`GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE`, `GIT_COMMON_DIR`, `GIT_OBJECT_DIRECTORY`, `GIT_ALTERNATE_OBJECT_DIRECTORIES`, `GIT_QUARANTINE_PATH`), running hook installation and hook execution in a temporary repository leaves the host repository's `.git/config` bytes and branch set invariant.
- **Mutation Scope**: n/a (test harness and git hook runner; core domain mutation suite unchanged).

## Definition of Done
1. A regression test runs the hook tests with `GIT_DIR` set and checks that the host `.git/config` and branch list are unchanged.
2. `git push` from a `spec-ops` worktree runs the pre-push hook cleanly.
3. The stray `feat/test-branch` is deleted, and the full suite passes.
