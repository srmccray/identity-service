---
id: '0069'
title: File-Backed Dev Mailbox and Mail CLI
status: Complete
dependencies:
- TASK-0065
governing_adrs:
- ADR-0003
- ADR-0006
- ADR-0007
- ADR-0009
- ADR-0022
governing_prds:
- PRD-0009
governing_stories:
- US-0028
target_bc: devkit
---

# TASK-0069: File-Backed Dev Mailbox and Mail CLI

## Summary
Add `Settings.dev_mailbox_dir: str = ""` and a file-backed `EmailSender` writing `<dev_mailbox_dir>/*.json`, selected only when `app_env == "local"`, `ses_source_email` is empty, and `dev_mailbox_dir` is non-empty (preserving `InMemoryEmailSender` when `dev_mailbox_dir` is empty for `US-0010` tests); `scripts/dev.py up` sets `DEV_MAILBOX_DIR=.local/mailbox`. Expose `/_dev/mailbox` list/detail (supporting both `FileEmailSender` and `InMemoryEmailSender`) and `dev.py mail [--latest] [--json]` printing reset/invite links.

## Definition of Done (Blackbox Frontdoor TDD)
1. A password-reset request produces a mailbox entry whose link completes the reset.
2. Production and staging profiles never select the file sender.
3. `uv run spec-ops health`, `uv run pytest`, and `uv lock --check` pass; every file stays below 400 lines.

## Acceptance Criteria

```gherkin
Scenario: Reset email is visible
  Given a local sandbox without SES
  When a user requests a password reset
  Then dev.py mail --latest prints a working link
```

## Hypothesis Invariant Properties
- Every sent message is retrievable exactly once in order; sender selection is a pure function of settings.

## Mutation Testing Scope
- `src/devkit/mailbox.py` (>= 80% mutant kill).
