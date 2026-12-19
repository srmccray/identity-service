"""Tests and Hypothesis invariants for scripts/lambda_smoke.py (TASK-0019)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import lambda_smoke  # noqa: E402


def test_verify_lambda_handler_passes_offline() -> None:
    statuses = lambda_smoke.verify_lambda_handler()
    assert statuses == {
        "/healthz": 200,
        "/.well-known/openid-configuration": 200,
    }


def test_cli_checks_zip_budget_and_missing_file(tmp_path: Path) -> None:
    small_zip = tmp_path / "lambda.zip"
    small_zip.write_bytes(b"0" * 1024)

    assert lambda_smoke.main(["--zip", str(small_zip), "--max-zip-mb", "1"]) == 0
    assert (
        lambda_smoke.main(
            ["--zip", str(small_zip), "--max-zip-mb", "0.0005", "--skip-handler"]
        )
        == 1
    )
    assert (
        lambda_smoke.main(
            ["--zip", str(tmp_path / "missing.zip"), "--skip-handler"]
        )
        == 1
    )


def test_check_zip_budget_rejects_non_positive_limit(tmp_path: Path) -> None:
    archive = tmp_path / "a.zip"
    archive.write_bytes(b"x")
    with pytest.raises(ValueError, match="positive"):
        lambda_smoke.check_zip_budget(archive, 0)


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

    within, reported_mb = lambda_smoke.check_zip_budget(archive, max_mb)
    expected_mb = size_bytes / lambda_smoke.BYTES_PER_MB
    assert reported_mb == pytest.approx(expected_mb)
    assert within is (expected_mb <= max_mb)
