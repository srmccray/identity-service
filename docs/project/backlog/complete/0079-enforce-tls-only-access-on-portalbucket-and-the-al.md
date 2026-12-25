---
id: '0079'
title: "Enforce TLS-only access on PortalBucket and the alarm topic"
status: Complete
prs:
  - '#54'
created: 2026-12-24
target_bc: infra
dependencies:
  - TASK-0078
governing_adrs:
  - ADR-0024
governing_prds:
  - PRD-0011
governing_stories:
  - US-0034
---

# TASK-0079: Enforce TLS-only access on PortalBucket and the alarm topic

## Summary
The TASK-0078 cutover kept `enforceSSL: false` on two calls, so the swap would leave production unchanged: `createSiteBucket` (`PortalBucket`) and `ApiMonitoring` (alarm topic). ADR-0024 makes enabling it a separate follow-up. This is that follow-up: switch both to platform-cdk's default `enforceSSL: true`. That adds a TLS-only `AWS::S3::BucketPolicy` statement (`aws:SecureTransport=false` → Deny) and a TLS-only `AWS::SNS::TopicPolicy`.

## Problem Statement & Context
- CloudFront already reaches `PortalBucket` over HTTPS through OAC, and nothing calls the topic yet: it has no subscriber. Denying non-TLS requests should not affect real traffic, but the change is still to live resource policies, so it needs its own reviewed diff.
- movie-ranking-v2 runs with `enforceSSL: true` (platform-cdk default) on the same factories.

## Acceptance Criteria
```gherkin
Scenario: TLS-only policies are added without replacing any resource
  Given infra/lib/identity-service-stack.ts drops enforceSSL: false from createSiteBucket and ApiMonitoring
  When Devon runs cdk diff IdentityServiceStack and platform-ci aws-preflight --fail-on-replacement
  Then the diff only adds or modifies the PortalBucket bucket policy and the alarm topic policy, with zero replacements and zero deletions
  And after deploy, platform-ci smoke-check --check-db --check-oidc passes and the portal still loads through CloudFront
```

## Generative Property Invariants & Mutation Testing Scope
- **Invariant**: Synthesized `PortalBucket` bucket policy and `Monitoring` alarm topic policy each include an explicit `Deny` statement conditioned on `aws:SecureTransport: "false"`, while preserving all non-policy stack resources without replacement.
- **Mutation Scope**: n/a (CDK composition over `@srmccray/platform-cdk`, verified by `Template.fromStack`, `cdk-nag` `AwsSolutionsChecks`, and live `cdk diff`).

## Definition of Done
1. `infra/tests/cdk-template.test.ts` asserts a `aws:SecureTransport` Deny statement on the PortalBucket policy and on the topic policy, and removes the obsolete `AwsSolutions-S10` and `AwsSolutions-SNS3` `cdk-nag` suppressions.
2. The PR records the `cdk diff`, which must contain only policy additions or modifications. Merging is the owner's call, because it deploys.
3. All 3 required checks pass, and the live smoke check passes after deploy.
