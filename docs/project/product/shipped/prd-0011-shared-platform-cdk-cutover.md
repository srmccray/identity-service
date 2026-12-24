---
id: '0011'
title: Shared Platform CDK Cutover
status: Shipped
created: 2026-12-24
target_persona: "Devon"
component: infra
---

# PRD-0011 — Shared Platform CDK Cutover

## Who this is for

- **Devon (Serverless Platform Operator)**: Operates `auth.stephenmccray.com` and wants infrastructure fixes, such as least-privilege roles, edge routing and alarms, shared with every polyrepo service instead of hand-copied.

## What the person cannot do today

- `identity-service` maintains about 600 lines of CDK constructs in `infra/lib/` that duplicate `movie-ranking-v2`. These are now extracted into `srmccray/platform-cdk`, and `movie-ranking-v2` already consumes them.

## What good looks like

1. `infra/package.json` pins `@srmccray/platform-cdk` by 40-char commit SHA under `ignore-scripts=true`.
2. `infra/lib/` keeps only the stack composition and identity-specific constants.
3. The cutover deploys with 0 replacements and 0 deletions, OIDC discovery, JWKS and `/healthz?check_db=true` smoke checks pass, and all 3 required branch-protection checks stay green.

## What this does not do

- Change any runtime behavior, physical name, or `deploy.yml` output key.
- Enable `enforceSSL` on the portal bucket or alarm topic. That is a separate follow-up.

## Linked User Stories

- [`US-0034`: Cut infra over to SHA-pinned platform-cdk with zero replacements](../../user_stories/accepted/us-0034-cut-infra-over-to-sha-pinned-platform-cdk-with-zero-replacements.md)

## Implementing Backlog Tasks

- [`TASK-0078`: Cut infra over to SHA-pinned platform-cdk with zero replacements](../../backlog/complete/0078-cut-infra-over-to-sha-pinned-platform-cdk-zero-replac.md)
