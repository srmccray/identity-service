---
id: ADR-0024
title: "Adopt SHA-Pinned platform-cdk Constructs for Infrastructure"
status: Accepted
domain: "Infrastructure & Supply Chain"
date: '2026-12-24'
---

# ADR-0024: Adopt SHA-Pinned platform-cdk Constructs for Infrastructure

## Status
Accepted

## Context
`infra/lib/` hand-maintains about 600 lines of CDK constructs that `movie-ranking-v2` duplicates: the GitHub OIDC deploy and preflight roles (`deploy-role.ts`), custom-domain resolution (`domain.ts`), CloudFront/HTTP API edge routing with route throttles and the JWKS cache behavior (`edge-routing.ts`), and CloudWatch alarms (`monitoring.ts`). They have been extracted into `srmccray/platform-cdk` (`@srmccray/platform-cdk`). Its consumer-parity tests reproduce this repository's synthesized `IdentityServiceStack` resource for resource, and `movie-ranking-v2` cut over on 2026-12-24 with zero replacements (its ADR-0028).

## Decision
1. **Exact Git-SHA npm pin:** `infra/package.json` depends on `@srmccray/platform-cdk` as `git+https://github.com/srmccray/platform-cdk.git#<40-char-sha>`. Write it with `npm pkg set`, because `npm install <git-url>` rewrites it to `github:` shorthand, which `platform-ci supply-chain` rejects. `infra/.npmrc` keeps `ignore-scripts=true`, and `aws-cdk-lib`/`constructs` stay at the library's peer versions.
2. **Factories with identity overrides:**
   - `IdentityServiceStack` composes the platform-cdk factories. It keeps identity's construct ids (`PortalBucket`, `Distribution`, `LambdaIntegration`, `PortalOAC`, `Monitoring`), the `execute-api` origin, `$default` routes, one-month `logRetention`, the legacy output keys `deploy.yml` reads, and `enforceSSL: false` on the portal bucket and the alarm topic.
   - Service values stay in `infra/lib/identity-service-stack.ts`: names, `AUTH_ROUTE_THROTTLES`, the JWKS cache TTLs, environment, stage and domain context.
3. **Zero-replacement cutover:** the swap must synthesize the same resources, properties and outputs as before, apart from CDK `Metadata`. That holds for `prod`, a non-prod stage, and with every optional input set. `cdk diff IdentityServiceStack` must report 0 replacements and 0 deletions (`platform-ci aws-preflight --fail-on-replacement`).
4. **Follow-ups are separate PRs:** enabling `enforceSSL` on the bucket and topic adds Deny statements (additive, no replacement). It is a deliberate change with its own `cdk diff`, as are platform-cdk SHA upgrades.

## Consequences
- Deletes `infra/lib/{deploy-role,domain,edge-routing,monitoring}.ts` and shares future fixes with `movie-ranking-v2` and new services.
- The infra build fetches a public GitHub tarball at a fixed SHA over HTTPS, with no credentials.
- Construct ids and physical names are pinned by the library's parity tests, so an accidental replacement fails upstream CI first.
