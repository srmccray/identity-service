"""Tests and Hypothesis invariants for platform_ci.scaffold.lambda_smoke."""

from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from platform_ci.scaffold import check_zip_budget, run_lambda_smoke, verify_lambda_handler


def test_verify_lambda_handler_passes_offline() -> None:
    ok, messages = verify_lambda_handler(
        "lambda_handler:handler",
        default_test_env=True,
        check_oidc=True,
    )
    assert ok is True
    assert any("/healthz" in m for m in messages)
    assert any("/.well-known/openid-configuration" in m for m in messages)


def test_cli_checks_zip_budget_and_missing_file(tmp_path: Path) -> None:
    small_zip = tmp_path / "lambda.zip"
    small_zip.write_bytes(b"0" * 1024)

    assert run_lambda_smoke(["--zip", str(small_zip), "--max-zip-mb", "1"]) == 0
    assert run_lambda_smoke(["--zip", str(small_zip), "--max-zip-mb", "0.0005"]) == 1
    assert run_lambda_smoke(["--zip", str(tmp_path / "missing.zip")]) == 1


@settings(max_examples=40, deadline=None)
@given(
    size_bytes=st.integers(min_value=0, max_value=200_000),
    max_mb=st.floats(min_value=0.001, max_value=1.0, allow_nan=False, allow_infinity=False),
)
def test_check_zip_budget_boundary_property(
    tmp_path_factory: pytest.TempPathFactory,
    size_bytes: int,
    max_mb: float,
) -> None:
    tmp_dir = tmp_path_factory.mktemp("zip_budget")
    archive = tmp_dir / "bundle.zip"
    archive.write_bytes(b"a" * size_bytes)

    within, reported_mb, _msg = check_zip_budget(archive, max_mb)
    expected_mb = size_bytes / (1024.0 * 1024.0)
    assert reported_mb == pytest.approx(expected_mb)
    assert within is (expected_mb <= max_mb)
