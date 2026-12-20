"""Hypothesis property tests for S256 PKCE and refresh-family replay revocation (TASK-0006)."""

from __future__ import annotations

import asyncio
import string

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from authn.models import PortalSessionModel, RefreshFamilyModel, RefreshTokenModel  # noqa: F401
from authn.pkce import compute_s256_challenge, validate_code_verifier, verify_pkce_s256
from authn.session_service import SessionService
from core.database import Base
from core.errors import BadRequestError, UnauthorizedError

_VERIFIER_CHARS = st.sampled_from(list(string.ascii_letters + string.digits + "-._~"))


@settings(max_examples=30)
@given(
    v1=st.text(alphabet=_VERIFIER_CHARS, min_size=43, max_size=96),
    v2=st.text(alphabet=_VERIFIER_CHARS, min_size=43, max_size=96),
)
def test_s256_pkce_matches_only_exact_verifier(v1: str, v2: str) -> None:
    challenge = compute_s256_challenge(v1)
    assert verify_pkce_s256(v1, challenge) is True
    assert verify_pkce_s256(v2, challenge) is (v1 == v2)


def test_pkce_rejects_malformed_verifiers_and_challenges() -> None:
    with pytest.raises(BadRequestError, match="PKCE"):
        validate_code_verifier("short")
    with pytest.raises(BadRequestError, match="PKCE"):
        validate_code_verifier(123)  # type: ignore[arg-type]
    valid = "a" * 43
    challenge = compute_s256_challenge(valid)
    assert verify_pkce_s256("short", challenge) is False
    assert verify_pkce_s256(valid, "") is False
    assert verify_pkce_s256(123, challenge) is False  # type: ignore[arg-type]
    assert verify_pkce_s256(valid, None) is False  # type: ignore[arg-type]
    assert verify_pkce_s256(valid, "not-the-challenge") is False


@settings(max_examples=15, deadline=None)
@given(
    rotations_before_replay=st.integers(min_value=1, max_value=4),
    replay_index=st.integers(min_value=0, max_value=3),
)
def test_refresh_family_replay_revokes_all_descendants(
    rotations_before_replay: int,
    replay_index: int,
) -> None:
    target_replay = replay_index % rotations_before_replay

    async def _run() -> None:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        svc = SessionService()

        try:
            issued: list[str] = []
            async with session_factory() as session:
                rt0, _ = await svc.create_refresh_family(
                    session, user_id="user-prop", client_id="client-prop"
                )
                issued.append(rt0)
                current = rt0
                for _ in range(rotations_before_replay):
                    _, current = await svc.rotate_refresh_token(
                        session, raw_token=current, client_id="client-prop"
                    )
                    issued.append(current)
                await session.commit()

            replayed_token = issued[target_replay]
            latest_token = issued[-1]

            async with session_factory() as session:
                with pytest.raises(UnauthorizedError):
                    await svc.rotate_refresh_token(
                        session, raw_token=replayed_token, client_id="client-prop"
                    )

            async with session_factory() as session:
                with pytest.raises(UnauthorizedError):
                    await svc.rotate_refresh_token(
                        session, raw_token=latest_token, client_id="client-prop"
                    )
        finally:
            await engine.dispose()

    asyncio.run(_run())
