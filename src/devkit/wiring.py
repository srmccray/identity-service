"""Guarded devkit wiring invoked by the FastAPI composition root."""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from contextlib import AbstractAsyncContextManager
from pathlib import Path

from fastapi import FastAPI

from core.config import Settings
from devkit.guard import DevFeatureFlags, evaluate_dev_features
from devkit.mailbox import FileEmailSender
from devkit.mock_idp import create_mock_idp_router
from devkit.router import create_dev_router
from devkit.webhooks import dev_webhook_autodispatch_lifespan
from identity.email_port import EmailSender, InMemoryEmailSender

LifespanHook = Callable[[FastAPI], AbstractAsyncContextManager[None]]


def configure_dev_features(
    application: FastAPI,
    settings: Settings,
    *,
    environ: Mapping[str, str] | None = None,
) -> tuple[DevFeatureFlags, list[LifespanHook]]:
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
    application.state.dev_webhook_echo_events = []
    application.state.dev_webhook_secrets = []

    if settings.dev_mailbox_dir.strip():
        local_dir = Path(settings.dev_mailbox_dir.strip()).parent
        application.state.dev_local_dir = local_dir
        application.state.dev_webhook_log_path = local_dir / "webhooks.jsonl"
    else:
        application.state.dev_local_dir = None
        application.state.dev_webhook_log_path = None

    extra_hooks: list[LifespanHook] = []
    if flags.dev_routes_enabled:
        application.include_router(create_dev_router())
    if flags.mock_idp_enabled:
        application.include_router(create_mock_idp_router())
    if flags.webhook_autodispatch_enabled:
        extra_hooks.append(dev_webhook_autodispatch_lifespan)
    return flags, extra_hooks


def resolve_dev_email_sender(settings: Settings, flags: DevFeatureFlags) -> EmailSender:
    """Select FileEmailSender when local mailbox is enabled, else InMemoryEmailSender."""
    if flags.file_mailbox_enabled and settings.dev_mailbox_dir.strip():
        return FileEmailSender(
            Path(settings.dev_mailbox_dir.strip()),
            issuer=settings.issuer,
        )
    return InMemoryEmailSender()
