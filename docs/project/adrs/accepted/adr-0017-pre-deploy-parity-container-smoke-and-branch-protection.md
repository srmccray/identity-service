# ADR-0017: Pre-Deploy Parity, Container Smoke Testing, Migration Verification, and Branch Protection

## Status
Accepted

## Context
Recent production rollouts on `main` revealed a recurring blind spot: local hooks and PR checks passed consistently while `deploy.yml` failed after merge. Specifically:
- `scripts/package_lambda.sh` only ran with `--check` on pull requests, so Docker-only failures (`find: command not found` inside `public.ecr.aws/lambda/python:3.13` and `rm: cannot remove '/opt/package': Device or resource busy` on bind mounts) escaped until post-merge deployment.
- `infra/tests/stack.test.mjs` relied on string matching against TypeScript source files without compiling TypeScript (`tsc --noEmit`), synthesizing CloudFormation (`cdk synth`), or asserting rendered templates (`aws-cdk-lib/assertions`), allowing API Gateway `RouteSettings` casing, route dependency ordering, and IAM OIDC trust policy issues to reach AWS.
- Alembic migration tests ran solely against `aiosqlite`, which ignores PostgreSQL `VARCHAR(32)` length constraints on `alembic_version.version_num` and driver/SSL differences, letting an oversized revision ID pass PR checks.
- `main` had no branch protection or rulesets, `deploy.yml` lacked a `concurrency` lock, `ci.yml` path filters omitted `infra/**`, `portal/**`, and `alembic/**`, and local git hooks skipped `ruff`, shell linting, Node tests, and conditional CDK checks.
- Post-deploy smoke checks only verified `/healthz` and `/.well-known/jwks.json` with no Lambda alias rollback path.

## Decision
We enforce **Pre-Deploy Parity and Release Safety** across CI/CD, infrastructure, database migrations, local hooks, and SpecOps portfolio hygiene:
1. **Real Container Build & Smoke Gate**: Pull request CI builds the actual ARM64 Lambda artifact using `scripts/package_lambda.sh` inside `public.ecr.aws/lambda/python:3.13`, executes an in-container smoke invocation of `lambda_handler.handler`, and enforces an explicit zip size budget before merge.
2. **Real CDK Compilation, Synthesis, and Template Assertions**: Infrastructure tests execute `tsc --noEmit`, `cdk synth`, and `aws-cdk-lib/assertions` (`Template.fromStack(...)`) in PR CI; source-regex-only checks are insufficient for CloudFormation invariants.
3. **Live PostgreSQL Migration Gate & Revision Invariants**: PR CI runs Alembic `upgrade head` -> `downgrade base` -> `upgrade head` against a real PostgreSQL 16 service container, complemented by static/property tests enforcing `len(revision) <= 32` and a single migration head.
4. **Serialized Deployments, Complete Filters, Branch Protection, Hooks, and Rollback**:
   - `deploy.yml` enforces a non-cancelling `concurrency` group so overlapping pushes to `main` cannot race CDK, Alembic, and Lambda updates.
   - `ci.yml` triggers checks on `infra/**`, `portal/**`, `alembic/**`, and `.github/workflows/**` changes in addition to Python and SpecOps paths.
   - Repository `main` branch protection requires CI quality and pre-deploy verification checks to pass before merge, verified via an executable script.
   - Version-controlled local `pre-commit` and `pre-push` hooks plus `specops.toml` preflight mirror CI gates (`ruff`, shell syntax/`shellcheck`, `pytest`, Node tests, `uv lock --check`, and conditional `tsc`/`cdk synth`).
   - Production Lambda uses a `live` alias so failed deep post-deploy smoke checks (`/healthz`, `/.well-known/jwks.json`, `/.well-known/openid-configuration`, and Portal `/`) roll back automatically to the previous published version.

## Consequences
- **Positive**: Container packaging bugs, CDK/CloudFormation schema errors, and PostgreSQL migration defects fail fast on pull requests before reaching `main`; concurrent deploys cannot corrupt state; bad rollouts roll back cleanly.
- **Negative**: PR CI runtime increases moderately to pull/run the Lambda Python 3.13 image, Node CDK synth, and PostgreSQL 16 service container (mitigated by layer/dependency caching and scoped concurrency).
