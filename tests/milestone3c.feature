Feature: Milestone 3c supply-chain pinning, lockfile hardening, and periodic dependency review

  Scenario: US-0021 locked Python and Node dependencies with zero floating installs
    Given the Python and Node manifests, lockfiles, and CI workflows
    When dependency locking and audit configurations are inspected
    Then infra uses exact versions, package-lock.json, ignore-scripts, npm ci, and npm audit
    And Python dev tools are locked in uv.lock with zero unpinned uvx calls and full pip-audit

  Scenario: US-0022 immutable GitHub Actions SHAs, Docker digests, and pinning invariants
    Given all workflow files, Dockerfile, portal assets, and supply-chain invariants
    When pinning invariants execute across the repository
    Then every GitHub Action is SHA-pinned and every Docker image is digest-pinned
    And zero external CDN assets exist in portal and supply-chain checks pass cleanly

  Scenario: US-0023 periodic human-reviewed dependency audit and cooldown governance
    Given dependabot.yml, dependency-audit.yml, dependency_audit.py, AGENTS.md, and docs
    When periodic review automation and governance documentation are inspected
    Then automated Dependabot version-bump PRs are disabled across all ecosystems
    And the read-only monthly audit enforces a 7-day release-age cooldown window
    And AGENTS.md and Diataxis docs document the human-reviewed dependency update process
