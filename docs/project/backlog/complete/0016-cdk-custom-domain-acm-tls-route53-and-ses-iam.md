---
id: '0016'
title: CDK Custom Domain, ACM TLS Certificate, Optional Route 53 Alias, and SES/CDK
  IAM
status: Complete
dependencies:
- TASK-0010
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0006
- ADR-0010
- ADR-0015
governing_prds:
- PRD-0003
governing_stories:
- US-0011
target_bc: infra
---

# TASK-0016: CDK Custom Domain, ACM TLS Certificate, Optional Route 53 Alias, and SES/CDK IAM

## Summary
Extract custom domain resolution (`certificateArn` import or `hostedZoneId`-driven DNS-validated ACM certificate + CloudFront A/AAAA Route 53 Alias records) into `infra/lib/domain.ts`, attach `domainNames` + `certificate` to CloudFront in `infra/lib/identity-service-stack.ts`, add `ses:SendEmail` permissions for Lambda, grant `deployRole` SSM read + CDK deploy permissions, and wire optional context/env props in `infra/bin/infra.ts`.

## Definition of Done (Blackbox Frontdoor TDD)
1. CloudFront distribution attaches `domainNames` and ACM `certificate` when `certificateArn` or `hostedZoneId` is provided while remaining lookup-free offline by default.
2. Lambda role permits `ses:SendEmail`/`ses:SendRawEmail`; `deployRole` permits SSM parameter read and CDK bootstrap role assumption + `cloudformation:DescribeStacks`.
3. `node --test infra/tests/stack.test.mjs` verifies all CDK custom-domain, IAM, and secret-free invariants.

## Acceptance Criteria

```gherkin
Scenario: Attach auth.stephenmccray.com custom domain, ACM TLS certificate, and optional Route 53 alias to CloudFront in CDK
  Given the CDK stack definition in "infra/lib/identity-service-stack.ts" and "infra/lib/domain.ts"
  When the stack configures custom domain support and IAM grants
  Then CloudFront accepts "domainNames" and an ACM certificate, optional Route 53 A/AAAA aliases are supported, Lambda is granted "ses:SendEmail", and zero secret values are embedded
```

## Hypothesis Invariant Properties
- Covered via CDK template property invariants in `infra/tests/stack.test.mjs` alongside Python `US-0011` BDD verification.

## Mutation Testing Scope
- Covered via `infra/tests/stack.test.mjs` assertions (TypeScript CDK constructs; excluded from Python `mutmut` scope).
