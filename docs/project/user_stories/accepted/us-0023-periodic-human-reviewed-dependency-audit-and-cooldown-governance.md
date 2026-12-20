---
id: '0023'
title: "Periodic Human-Reviewed Dependency Audit and Cooldown Governance"
status: Accepted
created: 2026-12-19
persona: "Sam"
target_bc: "core"
feature: "FEAT-SEC-03"
governing_prd: "PRD-0007"
scenarios:
  - "Disable automated Dependabot version-bump PRs while keeping passive security alerts enabled"
  - "Run a scheduled read-only dependency audit workflow enforcing a 7-day release-age cooldown"
  - "Document the periodic human-reviewed dependency update process in Diataxis docs and AGENTS.md"
---

# US-0023 — Periodic Human-Reviewed Dependency Audit and Cooldown Governance

## Governing PRD
- [`PRD-0007: Supply-Chain Pinning, Lockfile Hardening & Periodic Dependency Review`](../../product/accepted/prd-0007-supply-chain-pinning-and-periodic-dependency-review.md)

## User Story

**As** Sam (operating a disciplined, low-noise dependency upgrade cadence),
**I want** automated version-bump bot PRs disabled, a scheduled read-only dependency audit report surfacing CVEs and outdated packages with a `>= 7 day` release-age cooldown, and a documented manual review runbook in Diataxis docs and `AGENTS.md`,
**So that** dependencies stay current through intentional human-reviewed batches rather than reactive bot churn or day-zero compromised releases.

## Acceptance Criteria

```gherkin
Scenario: Disable automated Dependabot version-bump PRs while keeping passive security alerts enabled
  Given ".github/dependabot.yml"
  When each configured package ecosystem is inspected
  Then every ecosystem sets "open-pull-requests-limit: 0" so no automatic version-bump PRs are opened

Scenario: Run a scheduled read-only dependency audit workflow enforcing a 7-day release-age cooldown
  Given ".github/workflows/dependency-audit.yml" and "scripts/dependency_audit.py"
  When the audit script computes the release-age cutoff and evaluates outdated or vulnerable packages
  Then the workflow runs read-only on a monthly schedule and supports manual dispatch
  And the report enforces at least a 7-day cooldown window before recommending non-emergency upgrades

Scenario: Document the periodic human-reviewed dependency update process in Diataxis docs and AGENTS.md
  Given "docs/how-to/infra/dependency-review.md", "AGENTS.md", and Milestone 3c BDD tests
  When governance docs and acceptance tests are inspected and executed
  Then locked versions, cooldown windows, lockfile diff review, and emergency CVE exceptions are documented
  And all Milestone 3c BDD scenarios pass cleanly
```
