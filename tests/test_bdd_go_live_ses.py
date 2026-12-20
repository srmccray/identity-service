"""Executable pytest-bdd scenarios for US-0010 production SES email delivery."""

from __future__ import annotations

import secrets
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from pytest_bdd import given, scenarios, then, when

from composition.app import create_app
from core.config import Settings
from identity.email_port import (
    InMemoryEmailSender,
    SESEmailSender,
    build_password_reset_message,
)

scenarios("go_live_ses.feature")


@pytest.fixture
def ses_bdd() -> dict[str, Any]:
    return {}


@given('Settings with an empty "ses_source_email" versus a configured "ses_source_email"')
def given_settings_pair(ses_bdd: dict[str, Any]) -> None:
    ses_bdd["local_settings"] = Settings(_env_file=None, ses_source_email="")
    ses_bdd["prod_settings"] = Settings(
        _env_file=None,
        ses_source_email="noreply@stephenmccray.com",
        aws_region="us-east-1",
        issuer="https://auth.stephenmccray.com",
    )


@when('"create_app" initializes the identity service without an explicit "email_sender" override')
def when_apps_initialized(ses_bdd: dict[str, Any]) -> None:
    ses_bdd["local_app"] = create_app(ses_bdd["local_settings"])
    ses_bdd["prod_app"] = create_app(ses_bdd["prod_settings"])


@then(
    'the default local configuration uses "InMemoryEmailSender" '
    'and the configured configuration uses "SESEmailSender"'
)
def then_verify_email_adapters(ses_bdd: dict[str, Any]) -> None:
    assert isinstance(ses_bdd["local_app"].state.email_sender, InMemoryEmailSender)
    assert isinstance(ses_bdd["prod_app"].state.email_sender, SESEmailSender)


@given('an issuer URL "https://auth.stephenmccray.com/" and a password reset token')
def given_issuer_and_token(ses_bdd: dict[str, Any]) -> None:
    ses_bdd["issuer"] = "https://auth.stephenmccray.com/"
    ses_bdd["token"] = f"reset-{secrets.token_urlsafe(12)}+?"


@when("the password reset message formatter constructs the outbound email body")
def when_format_reset_message(ses_bdd: dict[str, Any]) -> None:
    subject, body = build_password_reset_message(
        issuer=ses_bdd["issuer"],
        reset_token=ses_bdd["token"],
        expires_in_minutes=20,
    )
    ses_bdd["subject"] = subject
    ses_bdd["body"] = body


@then(
    'the message body contains a properly URL-encoded '
    '"https://auth.stephenmccray.com/reset-password?token=..." link alongside the expiry notice'
)
def then_body_contains_encoded_link(ses_bdd: dict[str, Any]) -> None:
    body: str = ses_bdd["body"]
    assert "20 minutes" in body
    link_line = next(line for line in body.splitlines() if line.startswith("https://"))
    parsed = urlparse(link_line)
    assert parsed.path == "/reset-password"
    assert parse_qs(parsed.query)["token"] == [ses_bdd["token"]]
