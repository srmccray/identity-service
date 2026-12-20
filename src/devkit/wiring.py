"""Guarded devkit wiring invoked by the FastAPI composition root."""

from __future__ import annotations

import os
from collections.abc import Mapping

from fastapi import FastAPI

from core.config import Settings
from devkit.guard import DevFeatureFlags, evaluate_dev_features
from devkit.router import create_dev_router


def configure_dev_features(
    application: FastAPI,
    settings: Settings,
    *,
    environ: Mapping[str, str] | None = None,
) -> DevFeatureFlags:
    """Validate runtime safety and attach /_dev routes only when app_env == 'local'."""
    env = environ if environ is not None else os.environ
    flags = evaluate_dev_features(
        app_env=settings.app_env,
        ses_source_email=settings.ses_source_email,
        dev_mailbox_dir=settings.dev_mailbox_dir,
        webhook_interval_seconds=settings.dev_webhook_dispatch_interval_seconds,
        ssm_parameter_prefix=settings.ssm_parameter_prefix,
        environ=env,
    )
    application.state.dev_features = flags
    if flags.dev_routes_enabled:
        application.include_router(create_dev_router())
    return flags
