# Serverless Infrastructure (`infra/`)

AWS CDK v2 TypeScript stack (`IdentityServiceStack`) composed from SHA-pinned [`@srmccray/platform-cdk`](https://github.com/srmccray/platform-cdk) factories (`ADR-0024`), provisioning CloudFront (`auth.stephenmccray.com`), TLS-only S3 + OAC for the Hosted Portal, edge-cached `/.well-known/*` (`openid-configuration`, `jwks.json`), API Gateway HTTP API with per-route throttling, ARM64 Python 3.13 container Lambda (`FastAPI + Mangum`) + ECR, CloudWatch alarms, and GitHub OIDC deploy/preflight IAM roles.

## Files

- `lib/identity-service-stack.ts`: Service-specific composition, `AUTH_ROUTE_THROTTLES`, `JwksEdgeCachePolicy` TTLs, SSM/SES wiring, and legacy CloudFormation output aliases.
- `bin/infra.ts`: CDK app entrypoint supporting `-c stage=staging` and context/env fallbacks (`HOSTED_ZONE_ID`, `ACM_CERTIFICATE_ARN`, `SES_SOURCE_EMAIL`, `ALERT_EMAIL`).
- `tests/`: Node wiring tests (`stack.test.mjs`) and `aws-cdk-lib/assertions` + `cdk-nag` `AwsSolutionsChecks` (`cdk-template.test.ts`).

## Verification

```bash
cd infra
npm ci --ignore-scripts
npm audit --audit-level=high
npm test
npx cdk synth --quiet
npx cdk synth -c stage=staging --quiet
HOSTED_ZONE_ID=<zone-id> npx cdk diff IdentityServiceStack --no-color
```

## Upgrading `@srmccray/platform-cdk`

Pin by exact 40-char commit SHA (`infra/.npmrc` enforces `ignore-scripts=true` and `save-exact=true`; never use `npm install <git-url>`, which writes `github:` shorthand):

```bash
npm --prefix infra pkg set "dependencies.@srmccray/platform-cdk=git+https://github.com/srmccray/platform-cdk.git#<40-char-sha>"
npm --prefix infra install --ignore-scripts
(cd infra && npm test && npx cdk synth --quiet)
```
