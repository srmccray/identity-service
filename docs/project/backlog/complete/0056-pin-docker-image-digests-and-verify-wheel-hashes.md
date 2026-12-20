---
id: '0056'
title: Pin Docker Image Digests and Verify Wheel Hashes in Dockerfile
status: Complete
dependencies:
- TASK-0034
- TASK-0049
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0011
- ADR-0012
- ADR-0018
- ADR-0020
governing_prds:
- PRD-0007
governing_stories:
- US-0022
target_bc: infra
---

# TASK-0056: Pin Docker Image Digests and Verify Wheel Hashes in `Dockerfile`

## Summary
Ensure container builds, CI databases, and scanners are bit-for-bit reproducible and cryptographically verified:
1. Pin `Dockerfile` images (`public.ecr.aws/lambda/python:3.13@sha256:...` and `ghcr.io/astral-sh/uv:0.7.x@sha256:...`) to immutable `@sha256:` digests.
2. Pin `.github/workflows/deploy.yml` service and scanner images (`postgres:16@sha256:...` and `aquasec/trivy:0.58.2@sha256:...`) to immutable `@sha256:` digests.
3. Remove `--no-hashes` from `uv export` in `Dockerfile` and pass `--require-hashes` to `uv pip install` so every installed Python wheel is hash-verified against `uv.lock`.

## Definition of Done (Blackbox Frontdoor TDD)
1. Every `FROM`, `COPY --from`, service `image:`, and `docker run` scanner image uses an immutable `@sha256:<64-hex>` digest.
2. `Dockerfile` keeps cryptographic hashes during `uv export` and enforces `--require-hashes` on `uv pip install`.
3. ARM64 container build, `lambda_smoke.py`, Trivy scan, and PostgreSQL 16 Alembic CI gate all pass cleanly.

## Acceptance Criteria

```gherkin
Scenario: Pin all Docker base, service, and scanner images to sha256 digests and verify wheel hashes
  Given "Dockerfile" and ".github/workflows/deploy.yml"
  When container image references and wheel install steps are inspected
  Then every "FROM", "COPY --from", service image, and scanner image specifies an "@sha256:" digest
  And "Dockerfile" exports wheel hashes and installs with "--require-hashes"
```

## Hypothesis Invariant Properties
- Digest validator accepts only `@sha256:[0-9a-f]{64}` references and rejects bare tags or mutable prefixes.

## Mutation Testing Scope
- Container and workflow hardening verified via contract tests and Docker CI smoke builds; excluded from `mutmut`.
