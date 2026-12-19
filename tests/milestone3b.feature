Feature: Milestone 3b autonomous delivery hardening, quality gates, and governance

  Scenario: US-0018 DB-aware smoke checks and path-scoped deploy workflows
    Given the Milestone 3b smoke check script and deploy workflows
    When the smoke check options and workflow filters are inspected
    Then smoke checks default to checking database readiness with cold-start retries
    And deploy workflows scope rollouts by changed paths while preserving manual dispatch
    And staging CDK synthesis and IAM simulation tooling are present

  Scenario: US-0019 static typing, mutation score gate, and supply-chain scanners
    Given the repository quality configuration and security workflows
    When typing, mutation, and supply-chain gates are inspected
    Then mypy is configured and wired into CI and pre-push
    And mutation testing enforces an 80 percent minimum kill score
    And pip-audit, Trivy, cdk-nag, and Dependabot are configured

  Scenario: US-0020 modular refactoring, synthetic canary, and small-PR governance
    Given the refactored modules, synthetic canary workflow, and AGENTS.md
    When file lengths, canary configuration, and governance invariants are checked
    Then every refactored core and infra module is strictly under 320 lines
    And the synthetic canary runs on a 6-hour schedule against production
    And AGENTS.md and Diataxis infra docs codify small-PR and isolated infra cutovers
