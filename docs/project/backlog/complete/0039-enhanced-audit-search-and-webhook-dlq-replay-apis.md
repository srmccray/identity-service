---
id: '0039'
title: Enhanced Audit Search and Webhook DLQ Replay APIs
status: Complete
dependencies:
- TASK-0002
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0007
- ADR-0016
governing_prds:
- PRD-0005
governing_stories:
- US-0017
target_bc: audit
---

# TASK-0039: Enhanced Audit Search and Webhook DLQ Replay APIs

## Summary
Extend `src/audit/router.py` and `src/audit/service.py` so operators can triage security events and webhook delivery failures through admin-protected HTTP frontdoors. Add `subject_id`, `since`, `until`, and `order=desc|asc` query filters to `GET /v1/audit-events`. Add `PATCH /v1/admin/webhooks/{id}` (update URL, `event_types`, `is_active`), `DELETE /v1/admin/webhooks/{id}`, `GET /v1/admin/webhooks/outbox` (paginated filter by `status=pending|delivered|failed` and `endpoint_id`), and `POST /v1/admin/webhooks/outbox/{id}/replay` to reset failed DLQ entries back to `pending` (clearing `last_error` and resetting attempts or allowing immediate retry).

## Definition of Done (Blackbox Frontdoor TDD)
1. `GET /v1/audit-events` supports `subject_id`, `since`, `until`, and `order` (`asc` or `desc`, preserving deterministic pagination).
2. `PATCH /v1/admin/webhooks/{id}` and `DELETE /v1/admin/webhooks/{id}` require `X-Admin-Key`, validate inputs, redact signing secrets, and return RFC 7807 `404` when missing.
3. `GET /v1/admin/webhooks/outbox` lists outbox deliveries filterable by `status` and `endpoint_id`, and `POST /v1/admin/webhooks/outbox/{id}/replay` resets a `failed` delivery to `pending` so `POST /v1/admin/webhooks/dispatch` delivers it.
4. Frontdoor pytest, Hypothesis, and BDD tests pass cleanly (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Filter audit events by subject and time window, manage webhook endpoints, and replay failed outbox DLQ deliveries
  Given recorded audit events and a failed webhook outbox delivery
  When an admin queries "GET /v1/audit-events" with "subject_id", "since", "until", and "order=desc", updates or deletes a webhook via "/v1/admin/webhooks/{id}", lists outbox items by status, and posts to "/v1/admin/webhooks/outbox/{id}/replay"
  Then audit events return matching records in the requested order
  And webhook endpoint mutations succeed with redacted secrets
  And replaying a failed outbox delivery resets it for delivery so dispatch can retry it
```

## Hypothesis Invariant Properties
- Ordering invariant: `order=desc` always yields monotonically non-increasing `seq`, and `order=asc` yields monotonically non-decreasing `seq` across all filter combinations.
- DLQ replay invariant: replaying a failed outbox item always transitions `status` to `pending` while preserving original `event_id` and `payload_json`.

## Mutation Testing Scope
- Target `src/audit/domain.py` and filter/replay logic in `src/audit/service.py` for >=80% mutant kill score under `mutmut`.
