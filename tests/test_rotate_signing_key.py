"""Unit and Hypothesis tests for scripts/rotate_signing_key.py (TASK-0041)."""

from __future__ import annotations

import json
import string
import sys
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from authn.keyring import Ed25519Keyring

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import bootstrap_ssm, rotate_signing_key  # noqa: E402


class _FakeSSM:
    def __init__(self, initial: dict[str, str]) -> None:
        self.store = dict(initial)

    def get_parameter(self, *, Name: str, WithDecryption: bool) -> dict[str, Any]:
        assert WithDecryption is True
        return {"Parameter": {"Name": Name, "Value": self.store[Name]}}

    def put_parameter(self, *, Name: str, Value: str, Type: str, Overwrite: bool) -> Any:
        assert Type == "SecureString"
        assert Overwrite is True
        self.store[Name] = Value
        return {"Version": 2}


def test_rotate_preserves_overlapping_verification_and_prune_enforces_safety(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    initial_json = bootstrap_ssm.generate_ed25519_signing_keys_json("kid-prod-1")
    ring_before = Ed25519Keyring.from_json(initial_json, issuer="https://auth.example.com")
    old_token = ring_before.mint_access_token(sub="user-1", aud="app-1")

    key_file = tmp_path / "keyring.json"
    key_file.write_text(initial_json, encoding="utf-8")

    # Dry-run prints redacted summary with zero private material and does not mutate file
    rc_dry = rotate_signing_key.main(["--file", str(key_file), "--new-kid", "kid-prod-2", "--dry-run"])
    assert rc_dry == 0
    dry_out = capsys.readouterr().out
    assert "PRIVATE KEY" not in dry_out
    assert json.loads(dry_out)["applied"] is False
    assert json.loads(key_file.read_text(encoding="utf-8"))["active_kid"] == "kid-prod-1"

    # Apply rotation -> both kid-prod-1 and kid-prod-2 verify tokens
    rc_apply = rotate_signing_key.main(["--file", str(key_file), "--new-kid", "kid-prod-2", "--apply"])
    assert rc_apply == 0
    capsys.readouterr()
    rotated_json = key_file.read_text(encoding="utf-8")
    ring_after = Ed25519Keyring.from_json(rotated_json, issuer="https://auth.example.com")
    assert ring_after.active_kid == "kid-prod-2"
    assert ring_after.verify_token(old_token, audience="app-1")["sub"] == "user-1"
    jwks_kids = {k["kid"] for k in ring_after.public_jwks()["keys"]}
    assert jwks_kids == {"kid-prod-1", "kid-prod-2"}

    # Refuses pruning active key
    assert rotate_signing_key.main(["--file", str(key_file), "--prune-kid", "kid-prod-2", "--apply"]) == 1
    capsys.readouterr()

    # Prunes retired key cleanly
    assert rotate_signing_key.main(["--file", str(key_file), "--prune-kid", "kid-prod-1", "--apply"]) == 0
    pruned_summary = json.loads(capsys.readouterr().out)
    assert pruned_summary["after"]["total_keys"] == 1

    # Refuses pruning last remaining key
    assert rotate_signing_key.main(["--file", str(key_file), "--prune-kid", "kid-prod-2", "--apply"]) == 1


def test_rotate_via_ssm_client(capsys: pytest.CaptureFixture[str]) -> None:
    ssm_param = "/identity-service/prod/" + "signing_keys"
    initial_json = bootstrap_ssm.generate_ed25519_signing_keys_json("kid-1")
    ssm = _FakeSSM({ssm_param: initial_json})
    rc = rotate_signing_key.main(
        [
            "--ssm-param",
            ssm_param,
            "--new-kid",
            "kid-2",
            "--apply",
        ],
        ssm_client=ssm,
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "PRIVATE KEY" not in out
    updated = json.loads(ssm.store[ssm_param])
    assert updated["active_kid"] == "kid-2"
    assert set(updated["keys"].keys()) == {"kid-1", "kid-2"}


@given(st.text(alphabet=string.ascii_lowercase + string.digits + "-", min_size=3, max_size=20))
def test_property_rotate_never_leaks_private_material_and_conserves_keys(suffix: str) -> None:
    initial_json = bootstrap_ssm.generate_ed25519_signing_keys_json("kid-base")
    new_kid = f"kid-rot-{suffix}"
    rotated_json = rotate_signing_key.rotate_keyring_payload(initial_json, new_kid=new_kid)
    summary = rotate_signing_key.format_redacted_keyring_summary(rotated_json)
    assert summary["active_kid"] == new_kid
    assert "kid-base" in summary["retiring_kids"]
    assert summary["total_keys"] == 2
    assert "PRIVATE KEY" not in json.dumps(summary)
    with pytest.raises(ValueError):
        rotate_signing_key.prune_keyring_payload(rotated_json, prune_kid=new_kid)
