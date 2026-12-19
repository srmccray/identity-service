# ADR-0018: AWS Lambda Container Images via ECR, Zero-Downtime Cutover, and CI/Docs Modernization

## Status
Accepted

## Date
2026-12-19

## Context
Through Milestone 2, `identity-service` packaged its FastAPI + Mangum runtime into a zip archive via `scripts/package_lambda.sh` (currently ~18.5 MB against a 35 MB budget). While reliable after Milestone 1c's container smoke gate (ADR-0017), custom zip packaging introduces bespoke dependency-bundling friction (missing AL2023 tools like `zip`/`find`, bind-mount cleanup edge cases, and AWS zip limits of 50 MB direct upload / 250 MB uncompressed). Moving to a standard multi-stage ARM64 OCI container image built with `uv --frozen` simplifies packaging and gives up to 10 GB of headroom at essentially the same near-$0/month serverless cost (avoiding Kubernetes/EKS overhead).

Two AWS deployment constraints govern this transition:
- AWS Lambda cannot mutate an existing function's `PackageType` in-place from `Zip` to `Image`.
- Hardcoding `functionName: "identity-service-api"` in CDK blocks CloudFormation from replacing the Lambda resource cleanly during a `Zip` → `Image` transition.

In parallel, CI workflows (`ci.yml`, `deploy.yml`, `deploy-pages.yml`) emit Node 20 deprecation warnings, omit `portal/tests/portal_m2.test.mjs` from automated runs, and skip GitHub Pages docs deployment because `spec-ops` CLI is not installed on standard GitHub runners.

## Decision
We adopt **AWS Lambda Container Images via ECR, Zero-Downtime Cutover, and CI/Docs Modernization**:
1. **Multi-Stage ARM64 Lambda Container Image**: Package the FastAPI + Mangum runtime as an ARM64 OCI image using a multi-stage `Dockerfile` based on `public.ecr.aws/lambda/python:3.13` and `uv` with `--frozen` lockfile installation, replacing `scripts/package_lambda.sh` zip builds and the 35 MB zip budget.
2. **Managed ECR Repository & Least-Privilege Deploy IAM**: Provision a CDK-managed ECR repository (`identity-service-api`) with a lifecycle rule retaining the latest 10 images (near-$0 storage cost) and grant `GitHubActionsDeployRole` least-privilege ECR authentication, push, and pull permissions.
3. **Zero-Downtime `DockerImageFunction` Cutover & Alias Rollback**: Use `lambda.DockerImageFunction` (`ARM_64`) with a new or CloudFormation-managed function name (e.g., `identity-service-api-img`) and `LiveAlias` so CloudFormation creates the container Lambda, updates API Gateway HTTP API integration, and removes the legacy zip function without custom-name replacement conflicts. `deploy.yml` resolves `LambdaFunctionName` and `EcrRepositoryUri` from CloudFormation stack outputs, smoke-invokes the ARM64 image on every pull request (preserving ADR-0017 parity), pushes tagged images to ECR on `main`, publishes a new Lambda version, promotes `live`, and rolls back automatically on deep smoke-check failure.
4. **Node 24 CI Workflows, Complete Portal Tests & Self-Contained Docs Build**: Upgrade GitHub Actions across `ci.yml`, `deploy.yml`, and `deploy-pages.yml` to Node 24-compatible versions, execute all `portal/tests/*.test.mjs` suites in CI, deploy, and local `pre-push` hooks, and build Diataxis static docs + `openapi.json` via a self-contained repository script in `deploy-pages.yml` so GitHub Pages always publishes cleanly.

## Consequences
- **Positive**: Eliminates custom zip packaging scripts and 50 MB/250 MB zip ceilings; aligns local/PR/prod runtime artifacts onto one standard ARM64 `Dockerfile`; delivers zero-downtime `Zip` → `Image` cutover with preserved `live` alias rollback; clears CI Node deprecation warnings, closes the Portal test gap, and activates live GitHub Pages docs.
- **Negative**: Adds minimal ECR storage cost (~$0.02/month for 10 images) and requires a one-time CloudFormation function replacement (`identity-service-api` → `identity-service-api-img`) where `deploy.yml` must read the function name from stack outputs rather than any stale `LAMBDA_FUNCTION_NAME` secret.
