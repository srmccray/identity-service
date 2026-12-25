# ADR-0025: Adopt Tagged First-Party Releases and Auto-Merged Pin Bumps

## Status
Accepted

## Date
2026-12-24

## Context
Amends ADR-0020, ADR-0023. Adopts platform-ci [ADR-0016](https://github.com/srmccray/platform-ci/blob/main/docs/project/adrs/accepted/adr-0016-tagged-first-party-releases-and-push-triggered-pin-bumps.md).

Every change to `platform-ci`, `platform-cdk` or `identity-client` has been carried into this repository by hand: a downstream task and PR that rewrites 40-char SHAs and relocks. First-party providers are already reviewed and CI-gated before they merge, so the 7-day cooldown and second human review add delay here without adding scrutiny. This repository is also a provider: `identity-client` (`packages/identity-client`) is consumed by movie-ranking-v2, local-weather.

## Decision
1. **First-party pin-bump PRs.** `.github/workflows/bump-pins.yml` listens for `first-party-release` and calls platform-ci `reusable-bump-pins.yml`. That workflow rewrites only the provider's SHA pins, relocks with this repository's pinned `uv` and `npm --ignore-scripts`, runs `platform-ci supply-chain`, and keeps one `platform-pins/<provider>` PR up to date.
2. **Gate exemption.** `[tool.platform_ci.specops_guard] first_party_owners = ["srmccray"]` lets `specops-guard --verify-pr` accept those PRs without a `SpecOps-Task` trailer, provided only `srmccray/*` SHA pins, `# <tag>` comments and lockfiles change. Every other non-docs PR still needs a refined task.
3. **Auto-merge.** Minor and patch bumps enable GitHub auto-merge, so they merge only after every required check passes. Major bumps wait for human review. The repository setting "Allow auto-merge" is on.
4. **Provider releases.** `.github/workflows/release.yml` calls `reusable-release.yml` on every green `main` CI run. It tags `identity-client-vX.Y.Z` from conventional commits and dispatches `first-party-release` to the consumers in:
   ```toml
   [tool.platform_ci.release]
   consumers = ["srmccray/movie-ranking-v2", "srmccray/local-weather"]
   tag_prefix = "identity-client-v"
   path = "packages/identity-client"
   ```
   Only commits touching `packages/identity-client` count. The baseline tag `identity-client-v0.3.0` marks `685e496`, the commit consumers already pin. Service-only changes never tag.

Third-party dependencies keep the `>= 7 day` cooldown, `open-pull-requests-limit: 0` and human-reviewed updates.

## Consequences
- **Positive**: Provider fixes arrive as CI-gated PRs within minutes of a release. Downstream bump tasks are only needed for breaking releases.
- **Negative**: A platform-ci regression reaches this repository as soon as its CI passes, and an identity-client release reaches movie-ranking-v2 and local-weather the same way, so their tests and smoke checks are the safety net. The `PLATFORM_BOT_CLIENT_ID` and `PLATFORM_BOT_PRIVATE_KEY` secrets (GitHub App `srmccray-platform-pins`) must stay valid.
