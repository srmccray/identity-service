"""Blackbox frontdoor tests for production SES email selection and reset links (TASK-0015)."""

from __future__ import annotations

import secrets
from urllib.parse import parse_qs, urlparse

from composition.app import create_app
from core.config import Settings
from identity.email_port import (
    InMemoryEmailSender,
    SESEmailSender,
    build_password_reset_link,
    build_password_reset_message,
)


def test_create_app_selects_email_sender_from_settings_and_ssm() -> None:
    local_app = create_app(Settings(_env_file=None, ses_source_email=""))
    assert isinstance(local_app.state.email_sender, InMemoryEmailSender)

    prod_settings = Settings(
        _env_file=None,
        app_env="production",
        ssm_parameter_prefix="/identity-service/prod",
        ssm_loader=lambda _prefix: {
            "SES_SOURCE_EMAIL": "noreply@stephenmccray.com",
            "AWS_REGION": "us-east-1",
            "ISSUER": "https://auth.stephenmccray.com/",
        },
    )
    prod_app = create_app(prod_settings)
    assert isinstance(prod_app.state.email_sender, SESEmailSender)

    explicit_sender = InMemoryEmailSender()
    overridden_app = create_app(prod_settings, email_sender=explicit_sender)
    assert overridden_app.state.email_sender is explicit_sender


def test_build_password_reset_message_includes_clickable_portal_link() -> None:
    token = f"tok-{secrets.token_urlsafe(12)}+a/b=c"
    link = build_password_reset_link("https://auth.stephenmccray.com///", token)
    parsed = urlparse(link)
    assert parsed.scheme == "https"
    assert parsed.netloc == "auth.stephenmccray.com"
    assert parsed.path == "/reset-password"
    assert parse_qs(parsed.query)["token"] == [token]

    subject, body = build_password_reset_message(
        issuer="https://auth.stephenmccray.com/",
        reset_token=token,
        expires_in_minutes=15,
    )
    assert subject == "Reset your password"
    assert link in body
    assert "15 minutes" in body
    assert token in body
