---
id: '0019'
title: "Static Typing, Mutation Enforcement, and Supply-Chain Security Gates"
status: Accepted
created: 2026-12-19
persona: "Devon"
target_bc: "core"
feature: "FEAT-QUAL-01"
governing_prd: "PRD-0006"
scenarios:
  - "Enforce strict mypy static type checking across src/, packages/, and scripts/ in CI and local preflight"
  - "Enforce automated mutmut mutation kill score >=80% on core domain modules via CI workflow"
  - "Run pip-audit, cdk-nag assertions, container CVE scans, and Dependabot update configs"
---

# US-0019 — Static Typing, Mutation Enforcement, and Supply-Chain Security Gates

## Governing PRD
- [`PRD-0006: Autonomous Delivery Hardening, AWS Preflight & Quality Gates`](../../product/accepted/prd-0006-autonomous-delivery-hardening-and-aws-preflight.md)

## User Story

**As** Devon (maintaining reliability and supply-chain security for autonomous coding agents),
**I want** CI to enforce static typing (`mypy`), automated `mutmut` mutation testing (`>=80%`), `pip-audit`, `cdk-nag`, High/Critical container CVE scanning, and Dependabot update automation,
**So that** subtle type regressions, weak test suites, vulnerable packages, and misconfigured IaC policies are caught automatically.

## Acceptance Criteria

```gherkin
Scenario: Enforce strict mypy static type checking across src/, packages/, and scripts/ in CI and local preflight
  Given mypy configuration in "pyproject.toml" and workflows under ".github/workflows/"
  When mypy executes across "src/", "packages/identity-client/src/", and "scripts/"
  Then static type checking exits with zero errors and runs automatically in "ci.yml" and "pre-push"

Scenario: Enforce automated mutmut mutation kill score >=80% on core domain modules via CI workflow
  Given the mutation testing workflow and target domain modules
  When mutation testing evaluates the target domain modules
  Then the gate reports the killed mutant ratio and fails if the score falls below 80 percent

Scenario: Run pip-audit, cdk-nag assertions, container CVE scans, and Dependabot update configs
  Given "uv.lock", "infra/tests/cdk-template.test.ts", the built ARM64 Lambda image, and ".github/dependabot.yml"
  When dependency, IaC, and container security checks execute
  Then "pip-audit" checks locked dependencies, "cdk-nag" validates synthesized templates, container scanning flags High/Critical CVEs, and Dependabot covers Actions, Python, Node, and Docker
```
