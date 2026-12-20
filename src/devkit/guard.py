"""Pure production safety guard and developer feature policy evaluation."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

VALID_APP_ENVS = frozenset({"local", "test", "staging", "production"})
_CLOUD_ENV_VARS = ("AWS_LAMBDA_FUNCTION_NAME", "AWS_EXECUTION_ENV")


@dataclass(frozen=True, slots=True)
class DevFeatureFlags:
    """Boolean feature gates derived from runtime environment settings."""

    dev_routes_enabled: bool
    file_mailbox_enabled: bool
    impersonation_enabled: bool
    mock_idp_enabled: bool
    webhook_autodispatch_enabled: bool

    @classmethod
    def all_disabled(cls) -> DevFeatureFlags:
        """Return a policy with every developer feature disabled."""
        return cls(
            dev_routes_enabled=False,
            file_mailbox_enabled=False,
            impersonation_enabled=False,
            mock_idp_enabled=False,
            webhook_autodispatch_enabled=False,
        )


def detect_cloud_runtime(
    *,
    environ: Mapping[str, str] | None = None,
    ssm_parameter_prefix: str = "",
) -> str | None:
    """Return a non-empty reason if cloud/Lambda/SSM runtime indicators are present."""
    env = environ if environ is not None else os.environ
    for var_name in _CLOUD_ENV_VARS:
        if str(env.get(var_name, "") or "").strip():
            return f"environment variable {var_name} is set"
    if str(ssm_parameter_prefix or "").strip():
        return "ssm_parameter_prefix is configured"
    return None


def assert_safe_environment(
    *,
    app_env: str,
    ssm_parameter_prefix: str = "",
    environ: Mapping[str, str] | None = None,
) -> None:
    """Fail closed if app_env is unknown or 'local' is active in a cloud runtime."""
    if app_env not in VALID_APP_ENVS:
        raise RuntimeError(
            f"Invalid app_env {app_env!r}; expected one of {sorted(VALID_APP_ENVS)}."
        )
    if app_env != "local":
        return
    cloud_reason = detect_cloud_runtime(
        environ=environ,
        ssm_parameter_prefix=ssm_parameter_prefix,
    )
    if cloud_reason is not None:
        raise RuntimeError(
            "Refusing to start with app_env='local' in a cloud/Lambda runtime "
            f"({cloud_reason}). Set APP_ENV=production or APP_ENV=staging."
        )


def evaluate_dev_features(
    *,
    app_env: str,
    ses_source_email: str = "",
    dev_mailbox_dir: str = "",
    webhook_interval_seconds: float = 0.0,
    ssm_parameter_prefix: str = "",
    environ: Mapping[str, str] | None = None,
) -> DevFeatureFlags:
    """Evaluate which developer sandbox features may be enabled for the runtime profile."""
    assert_safe_environment(
        app_env=app_env,
        ssm_parameter_prefix=ssm_parameter_prefix,
        environ=environ,
    )
    if app_env != "local":
        return DevFeatureFlags.all_disabled()

    has_ses = bool(str(ses_source_email or "").strip())
    has_mailbox_dir = bool(str(dev_mailbox_dir or "").strip())
    return DevFeatureFlags(
        dev_routes_enabled=True,
        file_mailbox_enabled=(not has_ses and has_mailbox_dir),
        impersonation_enabled=True,
        mock_idp_enabled=True,
        webhook_autodispatch_enabled=(float(webhook_interval_seconds) > 0.0),
    )
