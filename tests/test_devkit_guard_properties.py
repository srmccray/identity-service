"""Property-based and blackbox frontdoor tests for devkit safety guard (TASK-0065)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from composition.app import create_app
from composition.openapi_export import export_openapi_schema
from core.config import Settings
from devkit.guard import (
    assert_safe_environment,
    detect_cloud_runtime,
    evaluate_dev_features,
)

_NON_LOCAL_ENVS = st.sampled_from(["test", "staging", "production"])
_NON_EMPTY_TEXT = st.text(min_size=1, max_size=40).filter(lambda s: bool(s.strip()))


@given(
    app_env=_NON_LOCAL_ENVS,
    ses_email=st.text(max_size=40),
    mailbox_dir=st.text(max_size=40),
    interval=st.floats(min_value=0.0, max_value=60.0, allow_nan=False),
    ssm_prefix=st.text(max_size=40),
)
def test_property_non_local_disables_all_dev_features(
    app_env: str,
    ses_email: str,
    mailbox_dir: str,
    interval: float,
    ssm_prefix: str,
) -> None:
    flags = evaluate_dev_features(
        app_env=app_env,
        ses_source_email=ses_email,
        dev_mailbox_dir=mailbox_dir,
        webhook_interval_seconds=interval,
        ssm_parameter_prefix=ssm_prefix,
        environ={"AWS_LAMBDA_FUNCTION_NAME": "fn"},
    )
    assert flags.dev_routes_enabled is False
    assert flags.file_mailbox_enabled is False
    assert flags.impersonation_enabled is False
    assert flags.mock_idp_enabled is False
    assert flags.webhook_autodispatch_enabled is False


@given(
    env_key=st.sampled_from(["AWS_LAMBDA_FUNCTION_NAME", "AWS_EXECUTION_ENV"]),
    env_val=_NON_EMPTY_TEXT,
)
def test_property_local_rejects_cloud_runtime(env_key: str, env_val: str) -> None:
    assert detect_cloud_runtime(environ={env_key: env_val}) is not None
    with pytest.raises(RuntimeError, match="cloud/Lambda"):
        assert_safe_environment(app_env="local", environ={env_key: env_val})


@given(ssm_prefix=_NON_EMPTY_TEXT)
def test_property_local_rejects_ssm_prefix(ssm_prefix: str) -> None:
    assert detect_cloud_runtime(environ={}, ssm_parameter_prefix=ssm_prefix) is not None
    with pytest.raises(RuntimeError, match="ssm_parameter_prefix"):
        assert_safe_environment(
            app_env="local",
            ssm_parameter_prefix=ssm_prefix,
            environ={},
        )


def test_guard_rejects_unknown_app_env_and_allows_clean_local() -> None:
    with pytest.raises(RuntimeError, match="Invalid app_env"):
        assert_safe_environment(app_env="invalid", environ={})

    flags = evaluate_dev_features(
        app_env="local",
        ses_source_email="",
        dev_mailbox_dir="",
        webhook_interval_seconds=0.0,
        ssm_parameter_prefix="",
        environ={},
    )
    assert flags.dev_routes_enabled is True
    assert flags.file_mailbox_enabled is False
    assert flags.webhook_autodispatch_enabled is False

    mailbox_flags = evaluate_dev_features(
        app_env="local",
        ses_source_email="",
        dev_mailbox_dir=".local/mailbox",
        webhook_interval_seconds=2.0,
        ssm_parameter_prefix="",
        environ={},
    )
    assert mailbox_flags.file_mailbox_enabled is True
    assert mailbox_flags.webhook_autodispatch_enabled is True


def test_production_app_and_offline_openapi_exclude_dev_routes() -> None:
    prod_app = create_app(
        Settings(_env_file=None, app_env="production", database_url="sqlite+aiosqlite:///:memory:"),
        mount_portal=False,
    )
    client = TestClient(prod_app)
    assert client.get("/_dev/status").status_code == 404
    assert not any(p.startswith("/_dev") for p in prod_app.openapi()["paths"])

    exported = export_openapi_schema()
    assert not any(p.startswith("/_dev") for p in exported["paths"])


def test_local_app_exposes_dev_status_and_fails_on_lambda(monkeypatch: pytest.MonkeyPatch) -> None:
    local_app = create_app(
        Settings(_env_file=None, app_env="local", database_url="sqlite+aiosqlite:///:memory:"),
        mount_portal=False,
    )
    resp = TestClient(local_app).get("/_dev/status")
    assert resp.status_code == 200
    assert resp.json()["app_env"] == "local"

    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "identity-service-api-img")
    with pytest.raises(RuntimeError, match="AWS_LAMBDA_FUNCTION_NAME"):
        create_app(Settings(_env_file=None, app_env="local"))
