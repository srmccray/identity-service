"""Hypothesis property-based tests for identity normalization, DTOs, and hashing."""

from __future__ import annotations

import asyncio
import json
import secrets
import string
from datetime import datetime, timezone

import argon2
import bcrypt
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from core.database import Base
from core.errors import ConflictError
from identity.domain import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    LinkedIdentityDTO,
    PasswordHasher,
    UserProfileDTO,
    ensure_utc_datetime,
    normalize_email,
    validate_password_policy,
)
from identity.models import UserModel  # noqa: F401
from identity.service import IdentityService

_ASCII_LOCAL_CHARS = st.sampled_from(list(string.ascii_lowercase + string.digits + "._+-"))
_DOMAIN_LABEL_CHARS = st.sampled_from(list(string.ascii_lowercase + string.digits))
_WHITESPACE = st.text(alphabet=st.sampled_from([" ", "\t", "\n"]), max_size=4)

_FAST_ARGON2 = argon2.PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1)
_FAST_HASHER = PasswordHasher(argon2_hasher=_FAST_ARGON2)


@st.composite
def valid_email_with_case_whitespace_variants(draw: st.DrawFn) -> tuple[str, str]:
    """Generate a valid email and a randomly cased, padded variation."""
    local_parts = draw(
        st.lists(
            st.text(alphabet=_ASCII_LOCAL_CHARS, min_size=1, max_size=6).filter(
                lambda s: not s.startswith(".") and not s.endswith(".") and ".." not in s
            ),
            min_size=1,
            max_size=2,
        )
    )
    local = ".".join(local_parts)
    if local.startswith(".") or local.endswith(".") or ".." in local:
        local = "user"
    domain_name = draw(st.text(alphabet=_DOMAIN_LABEL_CHARS, min_size=2, max_size=10))
    tld = draw(st.sampled_from(["com", "org", "net", "io", "dev"]))
    base = f"{local}@{domain_name}.{tld}"

    varied_chars = [
        ch.upper() if draw(st.booleans()) else ch.lower()
        for ch in base
    ]
    varied = f"{draw(_WHITESPACE)}{''.join(varied_chars)}{draw(_WHITESPACE)}"
    return base, varied


@given(pair=valid_email_with_case_whitespace_variants())
def test_email_normalization_is_idempotent_and_case_whitespace_invariant(
    pair: tuple[str, str],
) -> None:
    base, varied = pair
    norm_base = normalize_email(base)
    norm_varied = normalize_email(varied)

    assert norm_base == norm_varied
    assert normalize_email(norm_varied) == norm_varied
    assert norm_varied == norm_varied.strip().lower()


@given(
    bad=st.one_of(
        _WHITESPACE,
        st.text(alphabet=st.sampled_from(list("abcdef123.-_")), min_size=1, max_size=12),
        st.just("user@"),
        st.just("@example.com"),
        st.just("user@localhost"),
        st.just("user name@example.com"),
    )
)
def test_invalid_emails_raise_value_error(bad: str) -> None:
    with pytest.raises(ValueError):
        normalize_email(bad)


@given(
    user_id=st.uuids().map(str),
    pair=valid_email_with_case_whitespace_variants(),
    email_verified=st.booleans(),
    has_password=st.booleans(),
    is_active=st.booleans(),
    provider_subject=st.text(min_size=1, max_size=24),
)
def test_user_profile_dto_never_exposes_password_or_hash_fields(
    user_id: str,
    pair: tuple[str, str],
    email_verified: bool,
    has_password: bool,
    is_active: bool,
    provider_subject: str,
) -> None:
    now = datetime.now(timezone.utc)
    normalized = normalize_email(pair[0])
    dto = UserProfileDTO(
        id=user_id,
        email=normalized,
        email_verified=email_verified,
        has_password=has_password,
        is_active=is_active,
        linked_identities=[
            LinkedIdentityDTO(
                provider="google",
                provider_subject=provider_subject,
                email=normalized,
                linked_at=now,
            )
        ],
        created_at=now,
        updated_at=now,
    )
    dumped = dto.model_dump()
    parsed = json.loads(dto.model_dump_json())

    for forbidden_key in ("password", "password_hash", "hashed_password"):
        assert forbidden_key not in dumped
        assert forbidden_key not in parsed


@settings(max_examples=30)
@given(
    password=st.text(
        alphabet=st.characters(min_codepoint=33, max_codepoint=126),
        min_size=MIN_PASSWORD_LENGTH,
        max_size=64,
    ),
    wrong_password=st.text(min_size=0, max_size=80),
)
def test_argon2id_hashing_and_verification_invariants(
    password: str, wrong_password: str
) -> None:
    digest = _FAST_HASHER.hash_password(password)
    assert digest.startswith("$argon2id$")

    ok, upgrade = _FAST_HASHER.verify_and_check_upgrade(password, digest)
    assert ok is True
    assert upgrade is None

    if wrong_password != password:
        bad_ok, bad_upgrade = _FAST_HASHER.verify_and_check_upgrade(wrong_password, digest)
        assert bad_ok is False
        assert bad_upgrade is None


@given(
    short_pw=st.text(max_size=MIN_PASSWORD_LENGTH - 1),
    long_pw=st.text(min_size=MAX_PASSWORD_LENGTH + 1, max_size=MAX_PASSWORD_LENGTH + 20),
)
def test_hash_password_enforces_length_bounds(short_pw: str, long_pw: str) -> None:
    with pytest.raises(ValueError):
        _FAST_HASHER.hash_password(short_pw)
    with pytest.raises(ValueError):
        _FAST_HASHER.hash_password(long_pw)


@settings(max_examples=20)
@given(
    password=st.text(
        alphabet=st.characters(min_codepoint=33, max_codepoint=126),
        min_size=MIN_PASSWORD_LENGTH,
        max_size=50,
    ),
    prefix=st.sampled_from(["2a", "2b", "2y"]),
    wrong_password=st.text(min_size=0, max_size=90),
)
def test_legacy_bcrypt_upgrades_to_argon2id_and_never_raises_on_mismatch(
    password: str, prefix: str, wrong_password: str
) -> None:
    salt_prefix = "2b" if prefix == "2y" else prefix
    salt = bcrypt.gensalt(rounds=4, prefix=salt_prefix.encode("ascii"))
    legacy_hash = bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")
    if prefix == "2y":
        legacy_hash = "$2y$" + legacy_hash[4:]

    ok, upgraded = _FAST_HASHER.verify_and_check_upgrade(password, legacy_hash)
    assert ok is True
    assert upgraded is not None
    assert upgraded.startswith("$argon2id$")

    recheck_ok, recheck_upgrade = _FAST_HASHER.verify_and_check_upgrade(password, upgraded)
    assert recheck_ok is True
    assert recheck_upgrade is None

    if wrong_password != password:
        bad_ok, bad_upgrade = _FAST_HASHER.verify_and_check_upgrade(
            wrong_password, legacy_hash
        )
        assert bad_ok is False
        assert bad_upgrade is None


@settings(max_examples=10)
@given(
    password=st.text(
        alphabet=st.characters(min_codepoint=33, max_codepoint=126),
        min_size=MIN_PASSWORD_LENGTH,
        max_size=40,
    )
)
def test_argon2id_rehashes_when_parameters_increase(password: str) -> None:
    old_hasher = PasswordHasher(
        argon2_hasher=argon2.PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1)
    )
    new_hasher = PasswordHasher(
        argon2_hasher=argon2.PasswordHasher(time_cost=2, memory_cost=2048, parallelism=1)
    )
    old_digest = old_hasher.hash_password(password)
    ok, upgraded = new_hasher.verify_and_check_upgrade(password, old_digest)
    assert ok is True
    assert upgraded is not None
    assert upgraded.startswith("$argon2id$")
    assert upgraded != old_digest


@settings(max_examples=15)
@given(pair=valid_email_with_case_whitespace_variants())
def test_email_case_whitespace_variants_collide_on_register(
    pair: tuple[str, str],
) -> None:
    base, varied = pair

    async def _run() -> None:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        service = IdentityService(password_hasher=_FAST_HASHER)
        sample_pw = secrets.token_urlsafe(12)
        try:
            async with session_factory() as session:
                async with session.begin():
                    profile = await service.register_user(
                        session,
                        email=base,
                        password=sample_pw,
                    )
                    assert profile.email == normalize_email(varied)

            async with session_factory() as session:
                with pytest.raises(ConflictError):
                    async with session.begin():
                        await service.register_user(
                            session,
                            email=varied,
                            password=sample_pw,
                        )
        finally:
            await engine.dispose()

    asyncio.run(_run())


def test_ensure_utc_datetime_and_password_policy_boundaries() -> None:
    from datetime import timedelta

    naive = datetime(2026, 1, 2, 3, 4, 5)
    norm_naive = ensure_utc_datetime(naive)
    assert norm_naive.tzinfo == timezone.utc
    assert norm_naive.hour == 3

    plus_two = timezone(timedelta(hours=2))
    aware = datetime(2026, 1, 2, 5, 4, 5, tzinfo=plus_two)
    norm_aware = ensure_utc_datetime(aware)
    assert norm_aware.tzinfo == timezone.utc
    assert norm_aware.hour == 3

    assert normalize_email("USER@Example.COM") == "user@example.com"
    with pytest.raises(ValueError, match="string"):
        normalize_email(123)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="empty"):
        normalize_email("   ")

    with pytest.raises(ValueError, match="string"):
        validate_password_policy(None)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=str(MIN_PASSWORD_LENGTH)):
        validate_password_policy("a" * (MIN_PASSWORD_LENGTH - 1))
    with pytest.raises(ValueError, match=str(MAX_PASSWORD_LENGTH)):
        validate_password_policy("a" * (MAX_PASSWORD_LENGTH + 1))
    assert len(validate_password_policy("a" * MIN_PASSWORD_LENGTH)) == MIN_PASSWORD_LENGTH
    assert len(validate_password_policy("a" * MAX_PASSWORD_LENGTH)) == MAX_PASSWORD_LENGTH

    assert _FAST_HASHER.verify_and_check_upgrade("", "$argon2id$x") == (False, None)
    assert _FAST_HASHER.verify_and_check_upgrade("validpassword123", "") == (False, None)
    assert _FAST_HASHER.verify_and_check_upgrade("validpassword123", "unknown-hash") == (False, None)
    assert _FAST_HASHER.verify_and_check_upgrade("validpassword123", "$2b$04$invalid") == (False, None)
    assert _FAST_HASHER.verify_and_check_upgrade(123, "$argon2id$x") == (False, None)  # type: ignore[arg-type]
    assert _FAST_HASHER.verify_and_check_upgrade("validpassword123", None) == (False, None)  # type: ignore[arg-type]

    default_hasher = PasswordHasher()
    assert default_hasher._argon2 is not None
    # Verify exact boundary password upgrades cleanly from bcrypt (MIN) and argon2 (MAX)
    min_pw = "p" * MIN_PASSWORD_LENGTH
    legacy_min = bcrypt.hashpw(min_pw.encode("utf-8"), bcrypt.gensalt(rounds=4)).decode("utf-8")
    ok, upgraded = _FAST_HASHER.verify_and_check_upgrade(min_pw, legacy_min)
    assert ok is True and upgraded is not None and upgraded.startswith("$argon2id$")

    max_pw = "p" * MAX_PASSWORD_LENGTH
    old_argon = PasswordHasher(argon2_hasher=argon2.PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1))
    new_argon = PasswordHasher(argon2_hasher=argon2.PasswordHasher(time_cost=2, memory_cost=2048, parallelism=1))
    ok2, upgraded2 = new_argon.verify_and_check_upgrade(max_pw, old_argon.hash_password(max_pw))
    assert ok2 is True and upgraded2 is not None and upgraded2.startswith("$argon2id$")

    short_pw = "short"
    legacy_short = bcrypt.hashpw(short_pw.encode("utf-8"), bcrypt.gensalt(rounds=4)).decode("utf-8")
    ok3, upgraded3 = _FAST_HASHER.verify_and_check_upgrade(short_pw, legacy_short)
    assert ok3 is True and upgraded3 is not None and upgraded3.startswith("$argon2id$")
