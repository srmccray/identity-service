Feature: Milestone 4 operational wiring, acyclic composition root, and modularity (US-0024, US-0025)

  Scenario: Scheduled workflows and mutation configuration are hardened for live execution
    Given the scheduled workflows and pyproject mutation configuration
    When operational workflow contracts are inspected
    Then canary, mutation, and dependency audit workflows support schedule and workflow_dispatch
    And mutation testing uses mutmut 3 configuration with --all true and --require-mutants

  Scenario: CDK exposes a dedicated read-only AWS preflight role and PreflightRoleArn output
    Given the CDK deploy role and stack definitions
    When the preflight role contract is inspected
    Then createGitHubPreflightRole is defined and PreflightRoleArn is exported
    And optional ALERT_EMAIL fallback is supported in the CDK entrypoint

  Scenario: Composition root extraction eliminates core bounded-context cycles
    Given the src/composition package and src/core shared kernel
    When module imports and public entrypoints are inspected
    Then src/composition hosts app, milestone2_wiring, and openapi_export
    And src/core imports zero modules from domain bounded contexts
    And lambda_handler and export_openapi import from composition

  Scenario: Decomposed modularity Danger Zone modules remain strictly below 320 lines
    Given the refactored Milestone 4 service and test modules
    When their line counts are measured
    Then every refactored file and extracted helper is strictly below 320 lines
