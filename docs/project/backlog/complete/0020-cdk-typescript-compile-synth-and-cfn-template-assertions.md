---
id: '0020'
title: CDK TypeScript Compile, Synth, and CloudFormation Template Assertions
status: Complete
dependencies:
- TASK-0016
governing_adrs:
- ADR-0002
- ADR-0003
- ADR-0004
- ADR-0006
- ADR-0015
- ADR-0017
governing_prds:
- PRD-0004
governing_stories:
- US-0012
- US-0006
target_bc: infra
---

# TASK-0020: CDK TypeScript Compile, Synth, and CloudFormation Template Assertions

## Summary
Replace source-string-only verification in `infra/tests/stack.test.mjs` with real TypeScript compilation (`tsc --noEmit`), offline `cdk synth`, and `aws-cdk-lib/assertions` (`Template.fromStack(...)`) tests asserting the synthesized CloudFormation template. Run these checks in `.github/workflows/deploy.yml` `test-and-verify` on every pull request so API Gateway `RouteSettings` casing, route dependency ordering, CloudFront behaviors, IAM OIDC trust patterns, and secret-free env vars are verified directly against synthesized CloudFormation—closing the unfulfilled `US-0006` Scenario 3 promise.

## Definition of Done (Blackbox Frontdoor TDD)
1. `infra/package.json` defines typecheck and assertion test scripts executing `tsc --noEmit`, offline `cdk synth`, and `aws-cdk-lib/assertions` `Template.fromStack(...)` checks without AWS lookups.
2. Assertions validate API Gateway `RouteSettings` PascalCase throttle keys and route `DependsOn` entries, CloudFront `/.well-known/*` caching and SPA rewrite isolation, S3 OAC, ARM64 Python 3.13 Lambda with `ssm:GetParameters*`/`ses:SendEmail`, GitHub OIDC `sub` patterns (including `@id` suffixes), and zero hardcoded secret env keys.
3. `.github/workflows/deploy.yml` runs `tsc --noEmit`, `cdk synth`, and the CDK assertion suite on pull requests.
4. `infra/` tests and `pytest-bdd` scenarios covering `US-0006` and `US-0012` pass cleanly (`<500` lines per file).

## Acceptance Criteria

```gherkin
Scenario: Compile TypeScript, synthesize CloudFormation offline, and assert rendered CDK templates in pull request CI
  Given the CDK project under "infra/" and its test suite
  When PR CI executes TypeScript type-checking ("tsc --noEmit"), offline "cdk synth", and "aws-cdk-lib/assertions" tests
  Then CloudFormation compiles cleanly without AWS account lookups
  And template assertions verify API Gateway RouteSettings casing and route dependencies, CloudFront behaviors, IAM OIDC trust patterns, and zero hardcoded secrets
```

## Hypothesis Invariant Properties
- Synthesized template invariants verified deterministically across default and custom-domain prop combinations (`certificateArn` / `hostedZoneId` variants) with zero secret keys emitted.

## Mutation Testing Scope
- TypeScript CDK constructs verified via `tsc --noEmit`, `cdk synth`, and `aws-cdk-lib/assertions`; excluded from Python `mutmut` scope.
