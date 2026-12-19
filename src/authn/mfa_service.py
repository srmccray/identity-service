"""Application service for RFC 6238 TOTP MFA enrollment, step-up challenges, and recovery codes."""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from audit.service import AuditOutboxService
from authn.models_m2 import MfaChallengeModel, MfaRecoveryCodeModel, TotpFactorModel
from authn.totp import (
    build_otpauth_uri,
    generate_recovery_codes,
    generate_totp_secret,
    hash_recovery_code,
    verify_totp_code,
)
from core.errors import BadRequestError, NotFoundError, UnauthorizedError


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _hash_challenge(raw: str) -> str:
    return hashlib.sha256(raw.strip().encode("utf-8")).hexdigest()


class MfaService:
    """Manages TOTP MFA secrets, recovery codes, replay guards, and login step-up challenges."""

    def __init__(self, *, audit_service: AuditOutboxService) -> None:
        self._audit = audit_service

    async def has_confirmed_totp(self, session: AsyncSession, *, user_id: str) -> bool:
        confirmed = (
            await session.execute(
                select(TotpFactorModel.confirmed_at).where(TotpFactorModel.user_id == user_id)
            )
        ).scalar_one_or_none()
        return confirmed is not None

    async def get_status(self, session: AsyncSession, *, user_id: str) -> dict[str, Any]:
        factor = (
            await session.execute(select(TotpFactorModel).where(TotpFactorModel.user_id == user_id))
        ).scalar_one_or_none()
        remaining = (
            await session.execute(
                select(MfaRecoveryCodeModel.id).where(
                    MfaRecoveryCodeModel.user_id == user_id,
                    MfaRecoveryCodeModel.consumed_at.is_(None),
                )
            )
        ).scalars().all()
        return {
            "totp_enabled": bool(factor is not None and factor.confirmed_at is not None),
            "totp_pending": bool(factor is not None and factor.confirmed_at is None),
            "recovery_codes_remaining": len(remaining),
        }

    async def enroll_totp(
        self,
        session: AsyncSession,
        *,
        user_id: str,
        email: str,
        issuer: str = "auth.stephenmccray.com",
    ) -> dict[str, Any]:
        secret_b32 = generate_totp_secret()
        now = datetime.now(timezone.utc)
        existing = (
            await session.execute(select(TotpFactorModel).where(TotpFactorModel.user_id == user_id))
        ).scalar_one_or_none()
        if existing is not None:
            existing.secret_b32 = secret_b32
            existing.confirmed_at = None
            existing.last_used_step = None
        else:
            session.add(
                TotpFactorModel(
                    id=str(uuid.uuid4()),
                    user_id=user_id,
                    secret_b32=secret_b32,
                    confirmed_at=None,
                    last_used_step=None,
                    created_at=now,
                )
            )
        await session.flush()
        return {
            "secret": secret_b32,
            "otpauth_uri": build_otpauth_uri(
                secret_b32=secret_b32, account_email=email, issuer=issuer
            ),
        }

    async def confirm_totp(
        self, session: AsyncSession, *, user_id: str, code: str
    ) -> dict[str, Any]:
        factor = (
            await session.execute(select(TotpFactorModel).where(TotpFactorModel.user_id == user_id))
        ).scalar_one_or_none()
        if factor is None:
            raise NotFoundError("TOTP enrollment not started.")
        matched_step = verify_totp_code(
            secret_b32=factor.secret_b32,
            code=code,
            last_used_step=factor.last_used_step,
        )
        if matched_step is None:
            raise UnauthorizedError("Invalid or replayed TOTP code.")

        now = datetime.now(timezone.utc)
        factor.confirmed_at = now
        factor.last_used_step = matched_step

        await session.execute(
            delete(MfaRecoveryCodeModel).where(MfaRecoveryCodeModel.user_id == user_id)
        )
        recovery_codes = generate_recovery_codes(8)
        for raw_code in recovery_codes:
            session.add(
                MfaRecoveryCodeModel(
                    id=str(uuid.uuid4()),
                    user_id=user_id,
                    code_hash=hash_recovery_code(raw_code),
                    created_at=now,
                )
            )
        await session.flush()
        await self._audit.append_event(
            session,
            event_type="auth.mfa_totp_enabled",
            actor_id=user_id,
            subject_id=user_id,
            metadata={},
        )
        return {"totp_enabled": True, "recovery_codes": recovery_codes}

    async def create_mfa_challenge(
        self,
        session: AsyncSession,
        *,
        user_id: str,
        client_id: str,
        amr: tuple[str, ...] = ("pwd",),
        ttl_seconds: int = 300,
    ) -> str:
        raw = f"mfac_{secrets.token_urlsafe(32)}"
        now = datetime.now(timezone.utc)
        session.add(
            MfaChallengeModel(
                id=str(uuid.uuid4()),
                user_id=user_id,
                token_hash=_hash_challenge(raw),
                client_id=client_id,
                amr_json=json.dumps(list(amr)),
                expires_at=now + timedelta(seconds=ttl_seconds),
                created_at=now,
            )
        )
        await session.flush()
        return raw

    async def verify_code_or_recovery(
        self, session: AsyncSession, *, user_id: str, code: str
    ) -> str:
        factor = (
            await session.execute(select(TotpFactorModel).where(TotpFactorModel.user_id == user_id))
        ).scalar_one_or_none()
        if factor is None or factor.confirmed_at is None:
            raise BadRequestError("TOTP MFA is not enabled for this account.")

        matched_step = verify_totp_code(
            secret_b32=factor.secret_b32,
            code=code,
            last_used_step=factor.last_used_step,
        )
        if matched_step is not None:
            factor.last_used_step = matched_step
            await session.flush()
            return "otp"

        code_digest = hash_recovery_code(code)
        recovery_row = (
            await session.execute(
                select(MfaRecoveryCodeModel).where(
                    MfaRecoveryCodeModel.user_id == user_id,
                    MfaRecoveryCodeModel.code_hash == code_digest,
                    MfaRecoveryCodeModel.consumed_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if recovery_row is not None:
            recovery_row.consumed_at = datetime.now(timezone.utc)
            await session.flush()
            await self._audit.append_event(
                session,
                event_type="auth.mfa_recovery_used",
                actor_id=user_id,
                subject_id=user_id,
                metadata={},
            )
            return "otp"

        raise UnauthorizedError("Invalid or replayed MFA verification code.")

    async def consume_challenge_and_verify(
        self, session: AsyncSession, *, challenge_token: str, code: str
    ) -> tuple[str, str, list[str]]:
        digest = _hash_challenge(challenge_token)
        challenge = (
            await session.execute(
                select(MfaChallengeModel).where(MfaChallengeModel.token_hash == digest)
            )
        ).scalar_one_or_none()
        if challenge is None:
            raise UnauthorizedError("Invalid MFA challenge token.")
        now = datetime.now(timezone.utc)
        if challenge.consumed_at is not None or _ensure_utc(challenge.expires_at) <= now:
            raise UnauthorizedError("MFA challenge token has expired or already been used.")

        method_amr = await self.verify_code_or_recovery(
            session, user_id=challenge.user_id, code=code
        )
        challenge.consumed_at = now
        await session.flush()
        base_amr = list(json.loads(challenge.amr_json))
        if method_amr not in base_amr:
            base_amr.append(method_amr)
        return challenge.user_id, challenge.client_id, base_amr

    async def disable_totp(self, session: AsyncSession, *, user_id: str) -> None:
        await session.execute(delete(TotpFactorModel).where(TotpFactorModel.user_id == user_id))
        await session.execute(
            delete(MfaRecoveryCodeModel).where(MfaRecoveryCodeModel.user_id == user_id)
        )
        await session.flush()
        await self._audit.append_event(
            session,
            event_type="auth.mfa_totp_disabled",
            actor_id=user_id,
            subject_id=user_id,
            metadata={},
        )
