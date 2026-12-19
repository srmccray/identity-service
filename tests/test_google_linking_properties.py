"""Hypothesis property tests for login-factor preservation across link/unlink sequences (TASK-0007)."""

from __future__ import annotations

import asyncio
import secrets

import argon2
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from core.database import Base
from core.errors import ConflictError
from identity.domain import PasswordHasher
from identity.external_service import ExternalIdentityService
from identity.models import LinkedIdentityModel, PasswordResetTokenModel, UserModel  # noqa: F401
from identity.password_service import PasswordLifecycleService
from identity.service import IdentityService

_FAST_HASHER = PasswordHasher(
    argon2_hasher=argon2.PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1)
)


@settings(max_examples=15, deadline=None)
@given(
    ops=st.lists(
        st.sampled_from(["link_google", "link_github", "set_password", "unlink_google", "unlink_github"]),
        min_size=1,
        max_size=10,
    )
)
def test_user_always_retains_at_least_one_authentication_factor(ops: list[str]) -> None:
    async def _run() -> None:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

        id_svc = IdentityService(password_hasher=_FAST_HASHER)
        ext_svc = ExternalIdentityService()
        pw_svc = PasswordLifecycleService(password_hasher=_FAST_HASHER)

        try:
            async with session_factory() as session:
                async with session.begin():
                    profile = await ext_svc.find_or_create_external_user(
                        session,
                        provider="google",
                        provider_subject=f"g-{secrets.token_hex(6)}",
                        email="factor.prop@example.com",
                        email_verified=True,
                    )
                    user_id = profile.id

            for op in ops:
                async with session_factory() as session:
                    async with session.begin():
                        if op == "link_google":
                            try:
                                await ext_svc.link_external_identity(
                                    session,
                                    user_id=user_id,
                                    provider="google",
                                    provider_subject=f"g-{secrets.token_hex(6)}",
                                    email="factor.prop@example.com",
                                )
                            except ConflictError:
                                pass
                        elif op == "link_github":
                            try:
                                await ext_svc.link_external_identity(
                                    session,
                                    user_id=user_id,
                                    provider="github",
                                    provider_subject=f"gh-{secrets.token_hex(6)}",
                                    email="factor.prop@example.com",
                                )
                            except ConflictError:
                                pass
                        elif op == "set_password":
                            current = await id_svc.get_user_profile(session, user_id=user_id)
                            if not current.has_password:
                                await pw_svc.set_or_change_password(
                                    session,
                                    user_id=user_id,
                                    new_password=f"Factor-{secrets.token_hex(6)}!",
                                )
                        elif op in {"unlink_google", "unlink_github"}:
                            provider = op.removeprefix("unlink_")
                            current = await id_svc.get_user_profile(session, user_id=user_id)
                            if any(i.provider == provider for i in current.linked_identities):
                                factor_count = (1 if current.has_password else 0) + len(
                                    current.linked_identities
                                )
                                if factor_count <= 1:
                                    with pytest.raises(ConflictError):
                                        await ext_svc.unlink_external_identity(
                                            session, user_id=user_id, provider=provider
                                        )
                                else:
                                    await ext_svc.unlink_external_identity(
                                        session, user_id=user_id, provider=provider
                                    )

                        after = await id_svc.get_user_profile(session, user_id=user_id)
                        assert (1 if after.has_password else 0) + len(after.linked_identities) >= 1
        finally:
            await engine.dispose()

    asyncio.run(_run())
