---
id: '0029'
title: Hosted Portal Workspace Switcher and Invitations UI
status: Complete
dependencies:
- TASK-0027
- TASK-0028
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0013
- ADR-0016
governing_prds:
- PRD-0002
governing_stories:
- US-0007
- US-0008
target_bc: portal
---

# TASK-0029: Hosted Portal Workspace Switcher and Invitations UI

## Summary
Add a workspace switcher and lightweight workspace/invitation management UI to the Hosted Portal (`portal/assets/views/workspaces.js` plus a compact context switcher in `/account`) so users can toggle between Personal context and joined workspaces, create a shared workspace, invite/remove members, view role bindings, and accept `?invite=...` links safely without XSS or client-side token storage.

## Definition of Done (Blackbox Frontdoor TDD)
1. `/account` displays a context switcher (`Personal` + all joined workspaces) and never requires a workspace for personal users.
2. `/workspaces` view supports creating workspaces, listing members & roles, sending/revoking invitations, removing members, and accepting `?invite=<token>` links via existing cookie + `X-CSRF-Token` API helpers.
3. All rendered workspace names, slugs, emails, and roles use XSS-safe DOM escaping with zero `localStorage`/`sessionStorage` token persistence.
4. Verified via Node tests in `portal/tests/` covering switcher rendering, XSS escaping, and invitation acceptance flows (`<400` lines target per file).

## Acceptance Criteria

```gherkin
Scenario: Switch between Personal and shared workspace context and accept invitation in Hosted Portal
  Given Elena signs in to the Hosted Portal and holds an invitation token link
  When Elena accepts the invitation and switches context to "Friday Movie Club"
  Then the portal displays her workspace membership and role safely with zero token storage in Web Storage
```

## Hypothesis Invariant Properties
- Covered via Node property-style DOM escaping and state-transition checks in `portal/tests/` asserting zero raw HTML injection across arbitrary workspace names and slugs.

## Mutation Testing Scope
- JavaScript Portal views verified via `node --test portal/tests/portal.test.mjs`; excluded from Python `mutmut` scope.
