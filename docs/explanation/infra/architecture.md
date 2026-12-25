---
title: "AWS CDK Serverless Infrastructure Architecture & Domain Model"
bounded_context: "infra"
quadrant: "explanation"
status: "Accepted"
governing_prd: "PRD-0010, PRD-0011"
governing_story: "US-0025, US-0032, US-0033, US-0034"
---

# AWS CDK Serverless Infrastructure Architecture & Domain Model

Architectural overview and boundary invariants for the **AWS CDK Serverless Infrastructure** bounded context (`infra`) and its shared platform dependencies.

## Three-Tier Composition Architecture

1. **Service-Owned Composition (`src/composition/` & `infra/lib/identity-service-stack.ts`)**:
   - Runtime FastAPI assembly, Milestone 2 router wiring, and deterministic OpenAPI export live in `src/composition/` so `src/core/` and all domain bounded contexts remain acyclic (`uv run spec-ops health --architecture`, **ADR-0021**).
   - Infrastructure composition in `infra/lib/identity-service-stack.ts` retains service-owned values: `AUTH_ROUTE_THROTTLES`, `JwksEdgeCachePolicy` TTLs, SSM parameter prefix, SES permissions, `stage` isolation, and CloudFormation output keys consumed by `deploy.yml`.
2. **Shared Serverless CDK Primitives (`@srmccray/platform-cdk`, ADR-0024)**:
   - `IdentityServiceStack` composes SHA-pinned `@srmccray/platform-cdk` factories (`createSiteBucket`, `createApiRepository`, `createContainerFunction`, `createEdgeRouting`, `createGitHubDeployRole`, `createGitHubPreflightRole`, `ApiMonitoring`, `emitStandardOutputs`) under `ignore-scripts=true`.
   - `PortalBucket` and `ApiMonitoring` use `platform-cdk`'s default TLS-only resource policies (`enforceSSL: true`, denying `aws:SecureTransport=false`), verified by `cdk-nag` `AwsSolutionsChecks` and `cdk diff`.
3. **Dev-Only Shared CI/CD & PMaC Guardrails (`srmccray/platform-ci`, ADR-0023)**:
   - `platform-ci` is pinned by 40-char Git SHA in `[dependency-groups] dev` and `.github/workflows/*.yml`, keeping production exports (`uv export --no-dev --no-emit-workspace`) free of CI tooling while enforcing invariants, supply-chain pinning, hooks, AWS preflight, and reusable deployment workflows.

## Interactive 2D Visualizer
Explore this subsystem on the living project dependency canvas:

👉 **[Explore AWS CDK Serverless Infrastructure in Interactive 2D Visualizer](../../visualizer/?focus=infra#tab=canvas&focus=infra)**

## Specifications & Traceability
- **Governing ADRs**: [ADR-0021](../../project/adrs/accepted/adr-0021-dedicated-composition-root-preflight-role-and-verified-schedules.md), [ADR-0023](../../project/adrs/accepted/adr-0023-adopt-sha-pinned-platform-ci-toolkit-and-reusable-workflows.md), [ADR-0024](../../project/adrs/accepted/adr-0024-adopt-sha-pinned-platform-cdk-constructs.md)
- **Governing PRDs**: [PRD-0010](../../project/product/shipped/prd-0010-shared-platform-ci-cutover.md), [PRD-0011](../../project/product/shipped/prd-0011-shared-platform-cdk-cutover.md)
- **Governing Catalogs**: [User Stories Catalog](../../project/user_stories/PERSONAS.md) · [PRD Catalog](../../project/product/REGISTRY.md)
