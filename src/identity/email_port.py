"""Outbound email port and adapters for password lifecycle notifications."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, Protocol, runtime_checkable
from urllib.parse import urlencode

import boto3


@runtime_checkable
class EmailSender(Protocol):
    """Hexagonal port for sending identity lifecycle emails."""

    async def send_password_reset(
        self,
        *,
        to_email: str,
        reset_token: str,
        expires_in_minutes: int,
    ) -> None:
        """Deliver a single-use password reset token to the recipient email."""
        ...


class InMemoryEmailSender:
    """In-memory email adapter recording outbound messages for tests and local dev."""

    def __init__(self) -> None:
        self.sent_messages: list[dict[str, Any]] = []

    async def send_password_reset(
        self,
        *,
        to_email: str,
        reset_token: str,
        expires_in_minutes: int,
    ) -> None:
        """Record the outbound password reset notification in memory."""
        self.sent_messages.append(
            {
                "to_email": to_email,
                "reset_token": reset_token,
                "expires_in_minutes": expires_in_minutes,
                "sent_at": datetime.now(timezone.utc),
            }
        )


def build_password_reset_link(issuer: str, reset_token: str) -> str:
    """Build a URL-encoded Hosted Portal password reset link for the given issuer."""
    base = issuer.strip().rstrip("/")
    query = urlencode({"token": reset_token})
    return f"{base}/reset-password?{query}"


def build_password_reset_message(
    *,
    issuer: str,
    reset_token: str,
    expires_in_minutes: int,
) -> tuple[str, str]:
    """Return the subject and plain-text body for a password reset notification."""
    reset_link = build_password_reset_link(issuer, reset_token)
    subject = "Reset your password"
    body = (
        f"Reset your password within {expires_in_minutes} minutes by visiting:\n"
        f"{reset_link}\n\n"
        f"If the link does not open, use this single-use token: {reset_token}"
    )
    return subject, body


class SESEmailSender:
    """AWS SES email adapter for sending password reset notifications."""

    def __init__(
        self,
        region_name: str,
        source_email: str,
        issuer: str = "https://auth.stephenmccray.com",
    ) -> None:
        self._region_name = region_name
        self._source_email = source_email
        self._issuer = issuer
        self._client: Any | None = None

    def _get_client(self) -> Any:
        if self._client is None:
            self._client = boto3.client("ses", region_name=self._region_name)
        return self._client

    def _send_sync(
        self,
        *,
        to_email: str,
        reset_token: str,
        expires_in_minutes: int,
    ) -> None:
        client = self._get_client()
        subject, body = build_password_reset_message(
            issuer=self._issuer,
            reset_token=reset_token,
            expires_in_minutes=expires_in_minutes,
        )
        client.send_email(
            Source=self._source_email,
            Destination={"ToAddresses": [to_email]},
            Message={
                "Subject": {
                    "Data": subject,
                    "Charset": "UTF-8",
                },
                "Body": {
                    "Text": {
                        "Data": body,
                        "Charset": "UTF-8",
                    }
                },
            },
        )

    async def send_password_reset(
        self,
        *,
        to_email: str,
        reset_token: str,
        expires_in_minutes: int,
    ) -> None:
        """Send a password reset email via AWS SES without blocking the event loop."""
        await asyncio.to_thread(
            self._send_sync,
            to_email=to_email,
            reset_token=reset_token,
            expires_in_minutes=expires_in_minutes,
        )
