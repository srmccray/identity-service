"""Executable pytest-bdd acceptance scenarios for US-0015, US-0016, and US-0017 (TASK-0043)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import identity_client
import pytest
from platform_ci.scaffold import build_static_site
from pytest_bdd import given, scenarios, then, when

from authn.keyring import Ed25519Keyring

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import bootstrap_ssm, export_openapi, rotate_signing_key, seed_clients  # noqa: E402

scenarios("milestone3.feature")


@pytest.fixture
def m3_ctx() -> dict[str, Any]:
    return {}


@given("Milestone 3 infrastructure files and GitHub Actions workflows")
def given_m3_infra(m3_ctx: dict[str, Any]) -> None:
    m3_ctx["dockerfile"] = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    m3_ctx["stack"] = (REPO_ROOT / "infra" / "lib" / "identity-service-stack.ts").read_text(
        encoding="utf-8"
    )
    m3_ctx["ci_yml"] = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(
        encoding="utf-8"
    )
    m3_ctx["deploy_yml"] = (REPO_ROOT / ".github" / "workflows" / "deploy.yml").read_text(
        encoding="utf-8"
    )
    m3_ctx["pages_yml"] = (REPO_ROOT / ".github" / "workflows" / "deploy-pages.yml").read_text(
        encoding="utf-8"
    )


@when("the Dockerfile, CDK stack, workflows, and docs builder are validated")
def when_validate_m3_infra(m3_ctx: dict[str, Any], tmp_path: Path) -> None:
    m3_ctx["docs_out"] = tmp_path / "site"
    openapi_path = tmp_path / "openapi.json"
    export_openapi.main(["--out", str(openapi_path)])
    m3_ctx["docs_written"] = build_static_site(
        REPO_ROOT / "docs",
        m3_ctx["docs_out"],
        base_url="/identity-service/",
        site_title="Identity Service",
        openapi_file=openapi_path,
    )


@then("the container image and Node 24 workflows meet ADR-0018 invariants")
def then_infra_invariants_ok(m3_ctx: dict[str, Any]) -> None:
    assert "public.ecr.aws/lambda/python:3.13" in m3_ctx["dockerfile"]
    assert "DockerImageFunction" in m3_ctx["stack"]
    assert "identity-service-api-img" in m3_ctx["stack"]
    # EcrRepositoryUri and the other deploy.yml output keys come from platform-cdk
    # emitStandardOutputs; infra/tests/cdk-template.test.ts asserts them on the template.
    assert "emitStandardOutputs" in m3_ctx["stack"]
    assert "verify-lambda-container@" in m3_ctx["ci_yml"]
    assert "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1" in m3_ctx["ci_yml"]
    assert "reusable-deploy-serverless.yml@" in m3_ctx["deploy_yml"]
    assert "reusable-deploy-pages.yml@" in m3_ctx["pages_yml"]
    assert "openapi-export-cmd:" in m3_ctx["pages_yml"]


@then("the static docs builder produces Diataxis HTML and openapi.json")
def then_docs_built(m3_ctx: dict[str, Any]) -> None:
    assert len(m3_ctx["docs_written"]) >= 10
    assert (m3_ctx["docs_out"] / "index.html").is_file()
    assert (m3_ctx["docs_out"] / "openapi.json").is_file()


@given("the movie-ranking client manifest and identity-client 0.2.0 package")
def given_manifest_and_sdk(m3_ctx: dict[str, Any]) -> None:
    m3_ctx["desired"] = seed_clients.load_client_manifest(
        REPO_ROOT / "config" / "clients.movie-ranking.json"
    )


@when("the client sync plan runs twice and package metadata is checked")
def when_run_seed_plan(m3_ctx: dict[str, Any]) -> None:
    m3_ctx["first"] = seed_clients.plan_client_sync(m3_ctx["desired"], [])
    m3_ctx["second"] = seed_clients.plan_client_sync(
        m3_ctx["desired"], [m3_ctx["first"][0]["payload"]]
    )


@then("the first sync creates the client and the second sync is unchanged")
def then_seed_idempotent(m3_ctx: dict[str, Any]) -> None:
    assert m3_ctx["first"][0]["action"] == "create"
    assert m3_ctx["second"][0]["action"] == "unchanged"


@then("identity-client exposes version 0.2.0 or newer")
def then_sdk_version() -> None:
    parts = tuple(int(x) for x in identity_client.__version__.split("."))
    assert parts >= (0, 2, 0)


@given("a generated Ed25519 keyring and the Hosted Portal admin assets")
def given_keyring_and_admin_portal(m3_ctx: dict[str, Any]) -> None:
    raw = bootstrap_ssm.generate_ed25519_signing_keys_json("kid-bdd-1")
    ring = Ed25519Keyring.from_json(raw, issuer="https://auth.example.com")
    m3_ctx["raw_before"] = raw
    m3_ctx["old_token"] = ring.mint_access_token(sub="u-bdd", aud="app-bdd")
    m3_ctx["admin_assets"] = [
        (REPO_ROOT / "portal" / "assets" / rel).read_text(encoding="utf-8")
        for rel in ("api_admin.js", "views/admin.js", "views/admin_sections.js")
    ]


@when("the keyring rotates to a new kid and attempts to prune the active kid")
def when_rotate_and_prune(m3_ctx: dict[str, Any]) -> None:
    rotated = rotate_signing_key.rotate_keyring_payload(
        m3_ctx["raw_before"], new_kid="kid-bdd-2"
    )
    m3_ctx["rotated"] = rotated
    with pytest.raises(ValueError):
        rotate_signing_key.prune_keyring_payload(rotated, prune_kid="kid-bdd-2")


@then("both keys remain verifiable and pruning the active kid is rejected")
def then_rotation_safe(m3_ctx: dict[str, Any]) -> None:
    ring = Ed25519Keyring.from_json(m3_ctx["rotated"], issuer="https://auth.example.com")
    assert ring.active_kid == "kid-bdd-2"
    assert ring.verify_token(m3_ctx["old_token"], audience="app-bdd")["sub"] == "u-bdd"
    summary = rotate_signing_key.format_redacted_keyring_summary(m3_ctx["rotated"])
    assert "PRIVATE KEY" not in json.dumps(summary)


@then("the admin portal assets never persist credentials in localStorage")
def then_admin_no_local_storage(m3_ctx: dict[str, Any]) -> None:
    for src in m3_ctx["admin_assets"]:
        assert "localStorage" not in src
