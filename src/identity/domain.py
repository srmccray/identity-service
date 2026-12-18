"""Pure domain logic, value normalization, password hashing, and DTOs for identity."""

from __future__ import annotations

from datetime import datetime, timezone

import argon2
import bcrypt
from argon2.exceptions import Argon2Error
from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, Field

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 256
BCRYPT_PREFIXES = ("$2a$", "$2b$", "$2y$")
ARGON2_PREFIXES = ("$argon2id$", "$argon2i$", "$argon2d$")
SUPPORTED_HASH_PREFIXES = BCRYPT_PREFIXES + ARGON2_PREFIXES


def ensure_utc_datetime(value: datetime) -> datetime:
    """Normalize naive or offset-aware datetimes to timezone-aware UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def normalize_email(raw: str) -> str:
    """Strip whitespace, lowercase, and validate RFC email syntax."""
    if not isinstance(raw, str):
        raise ValueError("Email must be a string.")
    cleaned = raw.strip().lower()
    if not cleaned:
        raise ValueError("Email address must not be empty.")
    try:
        info = validate_email(cleaned, check_deliverability=False)
    except EmailNotValidError as exc:
        raise ValueError(f"Invalid email address: {exc}") from exc
    return info.normalized.lower()


def validate_password_policy(plain: str) -> str:
    """Validate plaintext password bounds (>= 8 and <= 256 characters)."""
    if not isinstance(plain, str):
        raise ValueError("Password must be a string.")
    if len(plain) < MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters long."
        )
    if len(plain) > MAX_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must not exceed {MAX_PASSWORD_LENGTH} characters."
        )
    return plain


class PasswordHasher:
    """Argon2id password hasher with transparent legacy bcrypt verification & upgrade."""

    def __init__(self, argon2_hasher: argon2.PasswordHasher | None = None) -> None:
        self._argon2 = argon2_hasher if argon2_hasher is not None else argon2.PasswordHasher()

    def hash_password(self, plain: str) -> str:
        """Validate password policy and return a fresh Argon2id digest."""
        validated = validate_password_policy(plain)
        return self._argon2.hash(validated)

    def verify_and_check_upgrade(
        self,
        plain: str,
        stored_hash: str,
    ) -> tuple[bool, str | None]:
        """Verify plaintext against Argon2id or legacy bcrypt without raising on mismatch.

        Returns ``(True, upgraded_argon2id_hash)`` when a legacy bcrypt hash or outdated
        Argon2 parameters succeed, ``(True, None)`` when current Argon2id succeeds, and
        ``(False, None)`` for any invalid password or unrecognized/corrupted hash.
        """
        if (
            not isinstance(plain, str)
            or not isinstance(stored_hash, str)
            or not plain
            or not stored_hash
        ):
            return False, None

        if stored_hash.startswith(BCRYPT_PREFIXES):
            return self._verify_bcrypt_and_upgrade(plain, stored_hash)

        if stored_hash.startswith("$argon2"):
            return self._verify_argon2_and_check_rehash(plain, stored_hash)

        return False, None

    def _verify_bcrypt_and_upgrade(
        self,
        plain: str,
        stored_hash: str,
    ) -> tuple[bool, str | None]:
        try:
            plain_bytes = plain.encode("utf-8")
            hash_bytes = stored_hash.encode("utf-8")
            matched = bcrypt.checkpw(plain_bytes, hash_bytes)
        except (ValueError, TypeError):
            return False, None

        if not matched:
            return False, None

        return True, self._upgrade_to_argon2(plain)

    def _verify_argon2_and_check_rehash(
        self,
        plain: str,
        stored_hash: str,
    ) -> tuple[bool, str | None]:
        try:
            self._argon2.verify(stored_hash, plain)
        except (Argon2Error, ValueError, TypeError):
            return False, None

        if self._argon2.check_needs_rehash(stored_hash):
            return True, self._upgrade_to_argon2(plain)
        return True, None

    def _upgrade_to_argon2(self, plain: str) -> str:
        if MIN_PASSWORD_LENGTH <= len(plain) <= MAX_PASSWORD_LENGTH:
            return self.hash_password(plain)
        return self._argon2.hash(plain)


class LinkedIdentityDTO(BaseModel):
    """Public representation of a federated identity linked to a user."""

    provider: str
    provider_subject: str
    email: str | None = None
    linked_at: datetime


class UserProfileDTO(BaseModel):
    """Public user profile DTO; strictly excludes credential hashes."""

    id: str
    email: str
    email_verified: bool
    has_password: bool
    is_active: bool
    linked_identities: list[LinkedIdentityDTO] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class V1MigrationUserInput(BaseModel):
    """Input record for idempotently importing movie-ranking v1 user accounts."""

    id: str
    email: str
    hashed_password: str | None = None
    google_id: str | None = None
    email_verified: bool = False
    is_active: bool = True
