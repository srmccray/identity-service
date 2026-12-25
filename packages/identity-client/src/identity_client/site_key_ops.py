"""Zero-downtime SSM + CloudFront KeyValueStore key-rotation CLI for platform-cdk viewerGate."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from identity_client.site_gate import (
    RELOAD_TTL_SECONDS,
    SITE_KEYS_PARAMETER_NAME,
    KeyRingSource,
    ReloadingKeyRing,
    SiteKeyRing,
)


def _ssm_loader(client: Any, prefix: str, parameter_name: str) -> Callable[[], str]:
    name = f"{prefix.rstrip('/')}/{parameter_name}"

    def load() -> str:
        response = client.get_parameter(Name=name, WithDecryption=True)
        return str(response["Parameter"]["Value"])

    return load


def build_site_key_ring_source(
    *,
    raw_keys: str = "",
    ssm_parameter_prefix: str = "",
    parameter_name: str = SITE_KEYS_PARAMETER_NAME,
    aws_region: str = "us-east-1",
    ssm_client: Any = None,
    reload_ttl_seconds: float = RELOAD_TTL_SECONDS,
) -> KeyRingSource:
    """Build a static, ephemeral, or SSM-reloading ``KeyRingSource``."""
    if not raw_keys.strip():
        ephemeral = SiteKeyRing.generate(datetime.now(UTC))
        return lambda: ephemeral
    initial = SiteKeyRing.parse(raw_keys)
    prefix = ssm_parameter_prefix.strip()
    if not prefix:
        return lambda: initial
    if ssm_client is None:
        import boto3

        ssm_client = boto3.client("ssm", region_name=aws_region)
    return ReloadingKeyRing(
        initial,
        _ssm_loader(ssm_client, prefix, parameter_name),
        ttl_seconds=reload_ttl_seconds,
    )

KVS_OUTPUT = "SiteKeyValueStoreArn"
DURATION_RE = re.compile(r"^(\d+)([smhd])$")
COMMANDS = ("init", "sync", "rotate", "retire", "revoke-all", "status")
DURATION_UNITS = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}


class RingStore(Protocol):
    """Primary storage backend for the ``SiteKeyRing`` (e.g., AWS SSM Parameter Store)."""

    def read(self) -> SiteKeyRing | None: ...
    def write(self, ring: SiteKeyRing) -> None: ...


class EdgeKeys(Protocol):
    """Edge key store backend (e.g., CloudFront KeyValueStore)."""

    def kids(self) -> set[str]: ...
    def put(self, kid: str, secret: str) -> None: ...
    def delete(self, kid: str) -> None: ...


def parse_duration(text: str) -> timedelta:
    """Parse durations like ``13h``, ``30m``, ``90s``, or ``7d`` into ``timedelta``."""
    match = DURATION_RE.match(text.strip())
    if not match:
        raise argparse.ArgumentTypeError(f"duration like 13h or 30m, got {text!r}")
    return timedelta(**{DURATION_UNITS[match.group(2)]: int(match.group(1))})


def _push_keys(ring: SiteKeyRing, edge: EdgeKeys, kids: Sequence[str]) -> None:
    for kid in kids:
        edge.put(kid, ring.keys[kid])


def _prune_keys(ring: SiteKeyRing, edge: EdgeKeys) -> list[str]:
    stale = sorted(edge.kids() - set(ring.keys))
    for kid in stale:
        edge.delete(kid)
    return stale


def run_site_key_command(
    command: str,
    store: RingStore,
    edge: Callable[[], EdgeKeys],
    *,
    now: datetime,
    older_than: timedelta = timedelta(hours=13),
    out: Callable[[str], None] = print,
) -> int:
    """Execute a zero-downtime key-ring lifecycle command (never logs secrets)."""
    if command not in COMMANDS:
        raise ValueError(f"Unsupported command {command!r}")

    ring = store.read()
    if command == "init":
        if ring is not None:
            out(f"{SITE_KEYS_PARAMETER_NAME} already exists (active {ring.active}); refusing to overwrite")
            return 1
        ring = SiteKeyRing.generate(now)
        store.write(ring)
        out(f"created {SITE_KEYS_PARAMETER_NAME} with active kid {ring.active}")
        return 0

    if ring is None:
        out(f"{SITE_KEYS_PARAMETER_NAME} is missing; run init first")
        return 1

    if command == "status":
        edge_kids = sorted(edge().kids())
        out(f"active {ring.active}; ssm kids {sorted(ring.keys)}; edge kids {edge_kids}")
        return 0

    keys = edge()
    if command == "sync":
        _push_keys(ring, keys, sorted(ring.keys))
        removed = _prune_keys(ring, keys)
        out(f"edge now holds {sorted(ring.keys)}; removed {removed}")
        return 0

    if command in {"rotate", "revoke-all"}:
        ring = ring.rotated(now)
        # Edge must accept the new kid before the primary store begins minting with it.
        _push_keys(ring, keys, [ring.active])
        store.write(ring)
        out(f"active kid is now {ring.active}")
        if command == "rotate":
            return 0
        older_than = timedelta(0)

    retired = ring.retired(now, older_than)
    # Primary store stops minting with retired kids before they are deleted from the edge.
    store.write(retired)
    removed = _prune_keys(retired, keys)
    out(f"retired {sorted(set(ring.keys) - set(retired.keys))}; removed {removed}")
    return 0


class SsmRingStore:
    """AWS SSM Parameter Store backend for ``SiteKeyRing``."""

    def __init__(self, client: Any, prefix: str, parameter_name: str = SITE_KEYS_PARAMETER_NAME) -> None:
        self.client = client
        self.name = f"{prefix.rstrip('/')}/{parameter_name}"

    def read(self) -> SiteKeyRing | None:
        try:
            response = self.client.get_parameter(Name=self.name, WithDecryption=True)
        except self.client.exceptions.ParameterNotFound:
            return None
        return SiteKeyRing.parse(str(response["Parameter"]["Value"]))

    def write(self, ring: SiteKeyRing) -> None:
        self.client.put_parameter(
            Name=self.name,
            Value=ring.dump(),
            Type="SecureString",
            Overwrite=True,
        )


class CliEdgeKeys:
    """``aws cloudfront-keyvaluestore`` wrapper (AWS CLI bundles SigV4A signing)."""

    def __init__(self, arn: str) -> None:
        self.arn = arn

    def call(self, *args: str, body: dict[str, str] | None = None) -> dict[str, Any]:
        command = ["aws", "cloudfront-keyvaluestore", *args, "--kvs-arn", self.arn]
        with tempfile.TemporaryDirectory() as tmp:
            if body is not None:
                path = Path(tmp) / "input.json"
                path.touch(mode=0o600)
                path.write_text(json.dumps(body), encoding="utf-8")
                command += ["--cli-input-json", f"file://{path}"]
            done = subprocess.run(command, capture_output=True, text=True, check=False)
        if done.returncode != 0:
            raise SystemExit(f"aws cloudfront-keyvaluestore {args[0]} failed: {done.stderr[-300:]}")
        return json.loads(done.stdout or "{}")

    def etag(self) -> str:
        return str(self.call("describe-key-value-store")["ETag"])

    def kids(self) -> set[str]:
        items = self.call("list-keys").get("Items", [])
        return {str(item["Key"]) for item in items}

    def put(self, kid: str, secret: str) -> None:
        self.call("put-key", body={"Key": kid, "Value": secret, "IfMatch": self.etag()})

    def delete(self, kid: str) -> None:
        self.call("delete-key", body={"Key": kid, "IfMatch": self.etag()})


def stack_output(cfn: Any, stack: str, key: str = KVS_OUTPUT) -> str:
    """Read a CloudFormation stack output value or exit with a clear diagnostic."""
    outputs = cfn.describe_stacks(StackName=stack)["Stacks"][0].get("Outputs", [])
    for output in outputs:
        if output["OutputKey"] == key:
            return str(output["OutputValue"])
    raise SystemExit(f"{stack} has no {key} output; deploy the gated stack first")


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint: ``python -m identity_client.site_key_ops <command> ...``."""
    parser = argparse.ArgumentParser(description="Manage viewerGate HS256 keys in SSM & CloudFront KVS.")
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("--prefix", default=os.environ.get("SSM_PARAMETER_PREFIX", ""))
    parser.add_argument("--stack", default="")
    parser.add_argument("--kvs-arn", default="", help=f"default: stack {KVS_OUTPUT} output")
    parser.add_argument("--kvs-output", default=KVS_OUTPUT)
    parser.add_argument("--parameter-name", default=SITE_KEYS_PARAMETER_NAME)
    parser.add_argument("--older-than", type=parse_duration, default=timedelta(hours=13))
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args(argv)

    if not str(args.prefix).strip():
        parser.error("--prefix (or SSM_PARAMETER_PREFIX env var) is required")

    import boto3

    store = SsmRingStore(
        boto3.client("ssm", region_name=args.region),
        args.prefix,
        parameter_name=args.parameter_name,
    )

    def edge() -> EdgeKeys:
        if args.kvs_arn:
            return CliEdgeKeys(args.kvs_arn)
        if not str(args.stack).strip():
            raise SystemExit("Either --kvs-arn or --stack is required")
        cfn = boto3.client("cloudformation", region_name=args.region)
        return CliEdgeKeys(stack_output(cfn, args.stack, args.kvs_output))

    return run_site_key_command(
        args.command,
        store,
        edge,
        now=datetime.now(UTC),
        older_than=args.older_than,
    )


__all__ = [
    "COMMANDS",
    "EdgeKeys",
    "KVS_OUTPUT",
    "RingStore",
    "CliEdgeKeys",
    "SsmRingStore",
    "build_site_key_ring_source",
    "main",
    "parse_duration",
    "run_site_key_command",
    "stack_output",
]

if __name__ == "__main__":
    sys.exit(main())
