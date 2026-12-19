Feature: Pre-deploy guardrails, hooks, rollback safety, and SpecOps hygiene

  Scenario: Verify Lambda container smoke check and archive size budget configuration
    Given the Lambda packaging and smoke scripts in the repository
    When "scripts/package_lambda.sh --check" and "scripts/lambda_smoke.py" execute
    Then packaging checks pass and lambda_handler serves /healthz and OIDC discovery with status 200

  Scenario: Verify CDK TypeScript compile, CloudFormation assertions, and workflow concurrency
    Given the CDK project under "infra/" and GitHub Actions workflows
    When "npm test" runs inside "infra/" and workflow YAML is checked
    Then synthesized CloudFormation assertions pass and deploy.yml enforces non-cancelling concurrency and Postgres 16 migrations

  Scenario: Verify local git hooks installation and deep smoke check contract
    Given "scripts/install_hooks.sh" and "scripts/smoke_check.py"
    When hooks are verified and smoke checks run against healthy and unhealthy responses
    Then managed hooks are installed and synchronized and smoke checks reject broken endpoints

  Scenario: Verify SpecOps registry completeness, relative links, and branch protection evaluation
    Given "scripts/ci_invariants.py" and "scripts/verify_branch_protection.py"
    When invariant checks execute against the repository and protection reports are evaluated
    Then zero oversized files, duplicate IDs, missing registry entries, or broken relative links are reported
