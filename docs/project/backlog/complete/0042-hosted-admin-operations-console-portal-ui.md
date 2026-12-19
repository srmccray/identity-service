---
id: '0042'
title: Hosted Admin Operations Console Portal UI (/admin)
status: Complete
dependencies:
- TASK-0036
- TASK-0039
- TASK-0040
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0012
- ADR-0013
governing_prds:
- PRD-0005
governing_stories:
- US-0017
target_bc: portal
---

# TASK-0042: Hosted Admin Operations Console Portal UI (`/admin`)

## Summary
Add a modular `/admin` route to the Hosted Portal SPA (`portal/assets/app.js`) split into focused modules under 400 lines each (`portal/assets/api_admin.js`, `portal/assets/views/admin.js`, `portal/assets/views/admin_sections.js`). Authenticate strictly via an operator-entered `X-Admin-Key` stored only in `sessionStorage` (cleared on Lock/tab close; never `localStorage`, cookies, or hardcoded constants). Provide four operational tabs: **Audit Log + 1-click Hash-Chain Verify**, **Webhooks & DLQ Replay/Dispatch**, **Users & Force-Revoke Sessions**, and **OIDC Clients**. Add Node tests in `portal/tests/portal_admin.test.mjs` wired into CI/pre-push.

## Definition of Done (Blackbox Frontdoor TDD)
1. `/admin` route mounts cleanly inside `portal/assets/app.js` with modular files (`api_admin.js`, `views/admin.js`, `views/admin_sections.js`), each strictly `<400` lines.
2. Operator-entered `<admin-key>` is stored only in `sessionStorage`, cleared on clicking Lock, never written to `localStorage` or cookies, and never hardcoded in JS/HTML.
3. All four tabs (**Audit Log + Verify**, **Webhooks & DLQ Replay/Dispatch**, **Users & Disable/Revoke**, **OIDC Clients**) escape HTML strictly and wire cleanly to the live admin APIs.
4. `portal/tests/portal_admin.test.mjs` tests unlock/lock, `sessionStorage`-only storage, XSS escaping, and tab rendering/actions, and executes in CI, deploy, and `pre-push`.

## Acceptance Criteria

```gherkin
Scenario: Operate audit, webhook DLQ, user containment, and OIDC client tabs from the Hosted Portal /admin console using sessionStorage-only credentials
  Given an operator navigating to "/admin" in the Hosted Portal SPA
  When the operator enters "<admin-key>" and interacts with the Audit Log, Webhooks/DLQ, Users, and OIDC Clients tabs
  Then the console stores the admin key exclusively in "sessionStorage" and clears it on lock
  And never writes the admin key to "localStorage", cookies, or hardcoded source constants
```

## Hypothesis Invariant Properties
- Existing Portal security/escaping invariants cover all admin table cells and form inputs rendered from API payloads.

## Mutation Testing Scope
- Portal JS modules verified via `node --test portal/tests/portal_admin.test.mjs` (plus existing portal tests) and Playwright/BDD checks; JS excluded from Python `mutmut`.
