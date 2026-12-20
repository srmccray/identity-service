Feature: Milestone 3 Container Lambda, Downstream Integration Kit, and Admin Operations
  As Devon and Priya operating and integrating auth.stephenmccray.com
  We want container Lambda deployments, turnkey downstream SDK tooling, and admin ops controls
  So that deployments, app integrations, and security triage are reliable and reproducible

  Scenario: ARM64 container Lambda, ECR cutover, Node 24 workflows, and live docs build
    Given Milestone 3 infrastructure files and GitHub Actions workflows
    When the Dockerfile, CDK stack, workflows, and docs builder are validated
    Then the container image and Node 24 workflows meet ADR-0018 invariants
    And the static docs builder produces Diataxis HTML and openapi.json

  Scenario: Declarative OIDC client seeding and identity-client 0.2.0 packaging
    Given the movie-ranking client manifest and identity-client 0.2.0 package
    When the client sync plan runs twice and package metadata is checked
    Then the first sync creates the client and the second sync is unchanged
    And identity-client exposes version 0.2.0 or newer

  Scenario: Overlapping Ed25519 key rotation, admin key pruning safety, and portal /admin storage
    Given a generated Ed25519 keyring and the Hosted Portal admin assets
    When the keyring rotates to a new kid and attempts to prune the active kid
    Then both keys remain verifiable and pruning the active kid is rejected
    And the admin portal assets never persist credentials in localStorage
