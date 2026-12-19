"""Application service for FIDO2/WebAuthn Passkey registration and authentication."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import webauthn
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from webauthn.helpers.structs import PublicKeyCredentialDescriptor

from audit.service import AuditOutboxService
from authn.models_m2 import WebAuthnChallengeModel, WebAuthnCredentialModel
from authn.passkeys import (
    b64url_decode,
    b64url_encode,
    ensure_monotonic_sign_count,
    resolve_expected_origin,
    resolve_rp_id,
)
from core.errors import NotFoundError, UnauthorizedError


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class PasskeyService:
    """Manages WebAuthn Passkey challenges, credentials, and counter replay checks."""

    def __init__(self, *, audit_service: AuditOutboxService, issuer: str) -> None:
        self._audit = audit_service
        self._rp_id = resolve_rp_id(issuer)
        self._origin = resolve_expected_origin(issuer)

    async def list_passkeys(self, session: AsyncSession, *, user_id: str) -> list[dict[str, Any]]:
        rows = (
            await session.execute(
                select(WebAuthnCredentialModel)
                .where(WebAuthnCredentialModel.user_id == user_id)
                .order_by(WebAuthnCredentialModel.created_at.asc())
            )
        ).scalars().all()
        return [
            {
                "id": r.id,
                "credential_id": r.credential_id_b64,
                "label": r.label,
                "sign_count": r.sign_count,
                "created_at": _ensure_utc(r.created_at).isoformat(),
                "last_used_at": _ensure_utc(r.last_used_at).isoformat() if r.last_used_at else None,
            }
            for r in rows
        ]

    async def delete_passkey(
        self, session: AsyncSession, *, user_id: str, credential_row_id: str
    ) -> None:
        row = (
            await session.execute(
                select(WebAuthnCredentialModel).where(
                    WebAuthnCredentialModel.id == credential_row_id,
                    WebAuthnCredentialModel.user_id == user_id,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Passkey not found.")
        await session.execute(
            delete(WebAuthnCredentialModel).where(WebAuthnCredentialModel.id == row.id)
        )
        await session.flush()

    async def begin_registration(
        self, session: AsyncSession, *, user_id: str, email: str
    ) -> dict[str, Any]:
        existing = (
            await session.execute(
                select(WebAuthnCredentialModel.credential_id_b64).where(
                    WebAuthnCredentialModel.user_id == user_id
                )
            )
        ).scalars().all()
        options = webauthn.generate_registration_options(
            rp_id=self._rp_id,
            rp_name="Identity Service",
            user_id=user_id.encode("utf-8"),
            user_name=email,
            user_display_name=email,
            exclude_credentials=[
                PublicKeyCredentialDescriptor(id=b64url_decode(cid)) for cid in existing
            ],
        )
        now = datetime.now(timezone.utc)
        challenge_b64 = b64url_encode(options.challenge)
        session.add(
            WebAuthnChallengeModel(
                id=str(uuid.uuid4()),
                user_id=user_id,
                purpose="register",
                challenge_b64=challenge_b64,
                expires_at=now + timedelta(minutes=5),
                created_at=now,
            )
        )
        await session.flush()
        return json.loads(webauthn.options_to_json(options))

    async def _consume_challenge(
        self, session: AsyncSession, *, challenge_b64: str, purpose: str, user_id: str | None = None
    ) -> bytes:
        row = (
            await session.execute(
                select(WebAuthnChallengeModel).where(
                    WebAuthnChallengeModel.challenge_b64 == challenge_b64,
                    WebAuthnChallengeModel.purpose == purpose,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise UnauthorizedError("Unknown WebAuthn challenge.")
        if user_id is not None and row.user_id != user_id:
            raise UnauthorizedError("WebAuthn challenge does not belong to this user.")
        now = datetime.now(timezone.utc)
        if row.consumed_at is not None or _ensure_utc(row.expires_at) <= now:
            raise UnauthorizedError("WebAuthn challenge has expired or already been used.")
        row.consumed_at = now
        await session.flush()
        return b64url_decode(row.challenge_b64)

    async def finish_registration(
        self,
        session: AsyncSession,
        *,
        user_id: str,
        challenge_b64: str,
        credential: dict[str, Any],
        label: str = "Passkey",
    ) -> dict[str, Any]:
        expected_challenge = await self._consume_challenge(
            session, challenge_b64=challenge_b64, purpose="register", user_id=user_id
        )
        try:
            verified = webauthn.verify_registration_response(
                credential=credential,
                expected_challenge=expected_challenge,
                expected_rp_id=self._rp_id,
                expected_origin=self._origin,
            )
        except Exception as exc:
            raise UnauthorizedError(f"Passkey registration failed: {exc}") from exc

        cred_id_b64 = b64url_encode(verified.credential_id)
        pub_key_b64 = b64url_encode(verified.credential_public_key)
        row = WebAuthnCredentialModel(
            id=str(uuid.uuid4()),
            user_id=user_id,
            credential_id_b64=cred_id_b64,
            public_key_b64=pub_key_b64,
            sign_count=int(verified.sign_count),
            label=label.strip()[:128] or "Passkey",
            created_at=datetime.now(timezone.utc),
        )
        session.add(row)
        await session.flush()
        await self._audit.append_event(
            session,
            event_type="auth.passkey_registered",
            actor_id=user_id,
            subject_id=row.id,
            metadata={"label": row.label},
        )
        return {
            "id": row.id,
            "credential_id": row.credential_id_b64,
            "label": row.label,
            "sign_count": row.sign_count,
        }

    async def begin_authentication(self, session: AsyncSession) -> dict[str, Any]:
        options = webauthn.generate_authentication_options(rp_id=self._rp_id)
        challenge_b64 = b64url_encode(options.challenge)
        session.add(
            WebAuthnChallengeModel(
                id=str(uuid.uuid4()),
                user_id=None,
                purpose="authenticate",
                challenge_b64=challenge_b64,
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
                created_at=datetime.now(timezone.utc),
            )
        )
        await session.flush()
        return json.loads(webauthn.options_to_json(options))

    async def finish_authentication(
        self,
        session: AsyncSession,
        *,
        challenge_b64: str,
        credential: dict[str, Any],
    ) -> str:
        expected_challenge = await self._consume_challenge(
            session, challenge_b64=challenge_b64, purpose="authenticate"
        )
        cred_id = str(credential.get("rawId") or credential.get("id") or "")
        row = (
            await session.execute(
                select(WebAuthnCredentialModel).where(
                    WebAuthnCredentialModel.credential_id_b64 == cred_id
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise UnauthorizedError("Unknown passkey credential.")

        try:
            verified = webauthn.verify_authentication_response(
                credential=credential,
                expected_challenge=expected_challenge,
                expected_rp_id=self._rp_id,
                expected_origin=self._origin,
                credential_public_key=b64url_decode(row.public_key_b64),
                credential_current_sign_count=row.sign_count,
            )
        except Exception as exc:
            await self._audit.append_event(
                session,
                event_type="auth.passkey_failed",
                actor_id=row.user_id,
                subject_id=row.id,
                metadata={"reason": str(exc)},
            )
            raise UnauthorizedError(f"Passkey authentication failed: {exc}") from exc

        try:
            ensure_monotonic_sign_count(row.sign_count, int(verified.new_sign_count))
        except UnauthorizedError:
            await self._audit.append_event(
                session,
                event_type="auth.passkey_cloned",
                actor_id=row.user_id,
                subject_id=row.id,
                metadata={"stored": row.sign_count, "received": int(verified.new_sign_count)},
            )
            raise

        row.sign_count = int(verified.new_sign_count)
        row.last_used_at = datetime.now(timezone.utc)
        await session.flush()
        await self._audit.append_event(
            session,
            event_type="auth.passkey_authenticated",
            actor_id=row.user_id,
            subject_id=row.id,
            metadata={},
        )
        return row.user_id
