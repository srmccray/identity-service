"""Frontdoor tests for scripts/bootstrap_ssm.py (TASK-0018)."""

from __future__ import annotations

import json
import secrets
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from authn.keyring import Ed25519Keyring  # noqa: E402
from core.config import Settings  # noqa: E402
from scripts import bootstrap_ssm  # noqa: E402


class _FakeSsmRecorder:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def put_parameter(
        self,
        *,
        Name: str,
        Value: str,
        Type: str,
        Overwrite: bool,
    ) -> dict[str, Any]:
        self.calls.append(
            {
                "Name": Name,
                "Value": Value,
                "Type": Type,
                "Overwrite": Overwrite,
            }
        )
        return {"Version": 1}


def test_generated_keys_load_in_ed25519_keyring() -> None:
    keys_json = bootstrap_ssm.generate_ed25519_signing_keys_json("kid-live-1")
    keyring = Ed25519Keyring.from_settings(
        Settings(_env_file=None, ed25519_signing_keys_json=keys_json)
    )
    assert keyring.active_kid == "kid-live-1"
    token = keyring.mint_access_token(sub="u-1", aud="identity-service")
    claims = keyring.verify_token(token, audience="identity-service")
    assert claims["sub"] == "u-1"


def test_bootstrap_cli_dry_run_redacts_secrets_and_apply_writes_secure_strings(
    capsys: Any,
) -> None:
    fake_db = f"postgresql+asyncpg://user:{secrets.token_hex(8)}@ep-test.neon.tech/neondb"
    fake_gsec = f"GOCSPX-{secrets.token_hex(10)}"

    code = bootstrap_ssm.main(
        [
            "--dry-run",
            "--database-url",
            fake_db,
            "--google-client-id",
            "google-cid-1",
            "--google-client-secret",
            fake_gsec,
            "--ses-source-email",
            "noreply@stephenmccray.com",
        ]
    )
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["applied"] is False
    params = out["parameters"]
    prefix = "/identity-service/prod"
    assert params[f"{prefix}/DATABASE_URL"].startswith("[REDACTED")
    assert params[f"{prefix}/ADMIN_API_KEY"].startswith("[REDACTED")
    assert params[f"{prefix}/GOOGLE_CLIENT_SECRET"].startswith("[REDACTED")
    assert params[f"{prefix}/SES_SOURCE_EMAIL"] == "noreply@stephenmccray.com"
    assert fake_db not in json.dumps(out)
    assert fake_gsec not in json.dumps(out)

    recorder = _FakeSsmRecorder()
    apply_code = bootstrap_ssm.main(
        [
            "--apply",
            "--database-url",
            fake_db,
            "--google-client-id",
            "google-cid-1",
            "--google-client-secret",
            fake_gsec,
        ],
        ssm_client=recorder,
    )
    assert apply_code == 0
    apply_out = json.loads(capsys.readouterr().out)
    assert apply_out["applied"] is True
    assert apply_out["count"] == len(recorder.calls)
    assert all(call["Type"] == "SecureString" and call["Overwrite"] is True for call in recorder.calls)
