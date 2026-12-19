"""Outbound email port and adapters for password lifecycle notifications."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, Protocol, runtime_checkable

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


class SESEmailSender:
    """AWS SES email adapter for sending password reset notifications."""

    def __init__(self, region_name: str, source_email: str) -> None:
        self._region_name = region_name
        self._source_email = source_email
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
        client.send_email(
            Source=self._source_email,
            Destination={"ToAddresses": [to_email]},
            Message={
                "Subject": {
                    "Data": "Reset your password",
                    "Charset": "UTF-8",
                },
                "Body": {
                    "Text": {
                        "Data": (
                            "Use the following single-use token within "
                            f"{expires_in_minutes} minutes to reset your password: "
                            f"{reset_token}"
                        ),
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
