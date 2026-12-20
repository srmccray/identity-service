"""File-backed local dev mailbox implementing EmailSender (TASK-0069)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from identity.email_port import (
    EmailSender,
    InMemoryEmailSender,
    build_password_reset_link,
    build_password_reset_message,
)


def _next_sequence_prefix(mailbox_dir: Path) -> int:
    existing = sorted(mailbox_dir.glob("*.json"))
    max_seq = 0
    for item in existing:
        head, _, _ = item.name.partition("-")
        if head.isdigit():
            max_seq = max(max_seq, int(head))
    return max_seq + 1


class FileEmailSender:
    """Local-only EmailSender writing JSON notifications to a .local/mailbox directory."""

    def __init__(self, mailbox_dir: Path, *, issuer: str = "http://localhost:8000") -> None:
        self._dir = Path(mailbox_dir)
        self._issuer = issuer

    @property
    def mailbox_dir(self) -> Path:
        """Return the directory holding serialized mailbox entries."""
        return self._dir

    async def send_password_reset(
        self,
        *,
        to_email: str,
        reset_token: str,
        expires_in_minutes: int,
    ) -> None:
        """Write a password-reset message JSON entry to the local mailbox directory."""
        self._dir.mkdir(parents=True, exist_ok=True)
        seq = _next_sequence_prefix(self._dir)
        reset_link = build_password_reset_link(self._issuer, reset_token)
        subject, body = build_password_reset_message(
            issuer=self._issuer,
            reset_token=reset_token,
            expires_in_minutes=expires_in_minutes,
        )
        msg_id = f"{seq:04d}-{uuid.uuid4().hex[:8]}"
        entry = {
            "id": msg_id,
            "to_email": to_email,
            "subject": subject,
            "body": body,
            "reset_link": reset_link,
            "reset_token": reset_token,
            "expires_in_minutes": expires_in_minutes,
            "sent_at": datetime.now(timezone.utc).isoformat(),
        }
        (self._dir / f"{msg_id}.json").write_text(
            json.dumps(entry, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )


def read_mailbox_messages(mailbox_dir: Path) -> list[dict[str, Any]]:
    """Read all local mailbox JSON messages in chronological order."""
    if not mailbox_dir.is_dir():
        return []
    messages: list[dict[str, Any]] = []
    for path in sorted(mailbox_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict):
            messages.append(data)
    return messages


def clear_mailbox(mailbox_dir: Path) -> int:
    """Delete all JSON messages in mailbox_dir and return count removed."""
    if not mailbox_dir.is_dir():
        return 0
    removed = 0
    for path in mailbox_dir.glob("*.json"):
        path.unlink(missing_ok=True)
        removed += 1
    return removed


def extract_mailbox_messages(sender: EmailSender, *, issuer: str) -> list[dict[str, Any]]:
    """Return normalized mailbox entries from FileEmailSender or InMemoryEmailSender."""
    if isinstance(sender, FileEmailSender):
        return read_mailbox_messages(sender.mailbox_dir)
    if isinstance(sender, InMemoryEmailSender):
        items: list[dict[str, Any]] = []
        for idx, msg in enumerate(sender.sent_messages, 1):
            token = str(msg.get("reset_token", ""))
            expires = int(msg.get("expires_in_minutes", 15))
            subject, body = build_password_reset_message(
                issuer=issuer,
                reset_token=token,
                expires_in_minutes=expires,
            )
            sent_at = msg.get("sent_at")
            sent_at_str = (
                sent_at.isoformat() if isinstance(sent_at, datetime) else str(sent_at or "")
            )
            items.append(
                {
                    "id": f"mem-{idx:04d}",
                    "to_email": str(msg.get("to_email", "")),
                    "subject": subject,
                    "body": body,
                    "reset_link": build_password_reset_link(issuer, token),
                    "reset_token": token,
                    "expires_in_minutes": expires,
                    "sent_at": sent_at_str,
                }
            )
        return items
    return []
