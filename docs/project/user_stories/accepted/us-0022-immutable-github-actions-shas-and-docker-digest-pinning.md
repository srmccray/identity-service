---
id: '0022'
title: "Immutable GitHub Actions SHAs, Docker Digests, and Pinning Invariants"
status: Accepted
created: 2026-12-19
persona: "Sam"
target_bc: "infra"
feature: "FEAT-SEC-02"
governing_prd: "PRD-0007"
scenarios:
  - "Pin every GitHub Actions uses reference to a 40-char commit SHA with exact setup-uv version"
  - "Pin all Docker base, service, and scanner images to sha256 digests and verify wheel hashes"
  - "Enforce supply-chain pinning and zero external portal CDN invariants automatically in CI"
---

# US-0022 — Immutable GitHub Actions SHAs, Docker Digests, and Pinning Invariants

## Governing PRD
- [`PRD-0007: Supply-Chain Pinning, Lockfile Hardening & Periodic Dependency Review`](../../product/accepted/prd-0007-supply-chain-pinning-and-periodic-dependency-review.md)

## User Story

**As** Sam (protecting CI pipelines and Lambda container images from tag hijacking),
**I want** every GitHub Action pinned to an immutable commit SHA, every container image pinned to a `@sha256:` digest, wheel hashes verified during container builds, and automated CI checks blocking regressions or external CDN scripts in `portal/`,
**So that** upstream tag mutations or tampered artifacts cannot silently compromise our build or runtime.

## Acceptance Criteria

```gherkin
Scenario: Pin every GitHub Actions uses reference to a 40-char commit SHA with exact setup-uv version
  Given all workflow files under ".github/workflows/"
  When every "uses:" entry and "setup-uv" configuration is parsed
  Then every third-party action is pinned to a 40-character hexadecimal commit SHA
  And zero workflows configure "version: \"latest\""

Scenario: Pin all Docker base, service, and scanner images to sha256 digests and verify wheel hashes
  Given "Dockerfile" and ".github/workflows/deploy.yml"
  When container image references and wheel install steps are inspected
  Then every "FROM", "COPY --from", service image, and scanner image specifies an "@sha256:" digest
  And "Dockerfile" exports wheel hashes and installs with "--require-hashes"

Scenario: Enforce supply-chain pinning and zero external portal CDN invariants automatically in CI
  Given "scripts/ci_invariants.py" and "portal/"
  When the supply-chain invariant check executes
  Then it flags floating Action tags, mutable Docker images, range pins in "infra/package.json", unpinned "uvx", and external CDN scripts in "portal/"
```
