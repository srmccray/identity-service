"""Hypothesis property tests for single-use password-reset token invariants (TASK-0004)."""

from __future__ import annotations

import asyncio
import secrets
from datetime import datetime, timedelta, timezone

import argon2
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from core.database import Base
from core.errors import BadRequestError
from identity.domain import PasswordHasher
from identity.email_port import InMemoryEmailSender
from identity.models import PasswordResetTokenModel, UserModel  # noqa: F401
from identity.password_service import PasswordLifecycleService
from identity.service import IdentityService

_FAST_HASHER = PasswordHasher(
    argon2_hasher=argon2.PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1)
)


@settings(max_examples=15, deadline=None)
@given(
    ttl_minutes=st.integers(min_value=1, max_value=120),
    elapsed_minutes=st.integers(min_value=0, max_value=240),
    replay_attempts=st.integers(min_value=1, max_value=3),
    wrong_token=st.text(min_size=1, max_size=40).filter(lambda s: len(s.strip()) > 0),
)
def test_password_reset_token_monotonic_single_use_and_ttl(
    ttl_minutes: int,
    elapsed_minutes: int,
    replay_attempts: int,
    wrong_token: str,
) -> None:
    async def _run() -> None:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

        email_sender = InMemoryEmailSender()
        id_svc = IdentityService(password_hasher=_FAST_HASHER)
        pw_svc = PasswordLifecycleService(email_sender=email_sender, password_hasher=_FAST_HASHER)

        issued_at = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
        confirm_at = issued_at + timedelta(minutes=elapsed_minutes)
        initial_pw = f"Init-{secrets.token_hex(6)}!"
        next_pw = f"Next-{secrets.token_hex(6)}!"

        try:
            async with session_factory() as session:
                async with session.begin():
                    await id_svc.register_user(
                        session,
                        email="prop.reset@example.com",
                        password=initial_pw,
                    )
                    await pw_svc.request_password_reset(
                        session,
                        email="prop.reset@example.com",
                        ttl_minutes=ttl_minutes,
                        now=issued_at,
                    )

            token = email_sender.sent_messages[0]["reset_token"]

            if wrong_token != token:
                async with session_factory() as session:
                    with pytest.raises(BadRequestError):
                        async with session.begin():
                            await pw_svc.confirm_password_reset(
                                session,
                                token=wrong_token,
                                new_password=next_pw,
                                now=confirm_at,
                            )

            should_succeed = elapsed_minutes < ttl_minutes
            async with session_factory() as session:
                if should_succeed:
                    async with session.begin():
                        await pw_svc.confirm_password_reset(
                            session,
                            token=token,
                            new_password=next_pw,
                            now=confirm_at,
                        )
                else:
                    with pytest.raises(BadRequestError):
                        async with session.begin():
                            await pw_svc.confirm_password_reset(
                                session,
                                token=token,
                                new_password=next_pw,
                                now=confirm_at,
                            )

            for _ in range(replay_attempts):
                async with session_factory() as session:
                    with pytest.raises(BadRequestError):
                        async with session.begin():
                            await pw_svc.confirm_password_reset(
                                session,
                                token=token,
                                new_password=f"Replay-{secrets.token_hex(6)}!",
                                now=confirm_at,
                            )
        finally:
            await engine.dispose()

    asyncio.run(_run())
