"""Persistent dev Ed25519 keyring, runtime admin key, and worktree port selection."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import socket
from collections.abc import Container
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from authn.keyring import Ed25519Keyring

_PORT_RANGE_START = 8100
_PORT_RANGE_SPAN = 800


def _write_private_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def ensure_persistent_keyring(local_dir: Path, *, issuer: str) -> tuple[Ed25519Keyring, Path]:
    """Load or generate a persistent Ed25519 keyring in .local/dev_signing_keys.json."""
    keyring_path = local_dir / "dev_signing_keys.json"
    if keyring_path.is_file():
        raw_json = keyring_path.read_text(encoding="utf-8")
        return Ed25519Keyring.from_json(raw_json, issuer=issuer), keyring_path

    kid = f"dev-{secrets.token_hex(4)}"
    private_key = Ed25519PrivateKey.generate()
    pem_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    payload = json.dumps(
        {"active_kid": kid, "keys": {kid: pem_bytes.decode("utf-8")}},
        indent=2,
        sort_keys=True,
    )
    _write_private_file(keyring_path, payload + "\n")
    return Ed25519Keyring.from_json(payload, issuer=issuer), keyring_path


def ensure_admin_api_key(local_dir: Path) -> tuple[str, Path]:
    """Load or generate a runtime-only admin API key in .local/admin_api_key."""
    key_path = local_dir / "admin_api_key"
    if key_path.is_file():
        existing = key_path.read_text(encoding="utf-8").strip()
        if existing:
            return existing, key_path
    generated = secrets.token_urlsafe(32)
    _write_private_file(key_path, generated + "\n")
    return generated, key_path


def _is_port_free(port: int, *, occupied_ports: Container[int] | None = None) -> bool:
    if occupied_ports is not None and port in occupied_ports:
        return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def select_worktree_port(
    worktree_root: Path,
    *,
    preferred_port: int | None = None,
    occupied_ports: Container[int] | None = None,
) -> int:
    """Pick a deterministic free port on 127.0.0.1 isolated per worktree path."""
    if preferred_port is not None:
        if preferred_port <= 0 or preferred_port > 65535:
            raise ValueError(f"Invalid port: {preferred_port}")
        if _is_port_free(preferred_port, occupied_ports=occupied_ports):
            return preferred_port

    digest = int(hashlib.sha256(str(worktree_root.resolve()).encode("utf-8")).hexdigest()[:8], 16)
    start_offset = digest % _PORT_RANGE_SPAN
    for delta in range(_PORT_RANGE_SPAN):
        candidate = _PORT_RANGE_START + ((start_offset + delta) % _PORT_RANGE_SPAN)
        if _is_port_free(candidate, occupied_ports=occupied_ports):
            return candidate
    raise RuntimeError("No free localhost TCP port found in range 8100..8899.")
