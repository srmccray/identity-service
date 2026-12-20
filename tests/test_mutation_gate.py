"""Unit and Hypothesis tests for scripts/check_mutation_score.py (TASK-0048)."""

from __future__ import annotations

import sys
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import check_mutation_score  # noqa: E402


def test_parse_mutmut_results_supports_lines_and_summary() -> None:
    per_line = "\n".join(
        [
            "src.audit.domain.x__mutmut_1: killed",
            "src.audit.domain.x__mutmut_2: killed",
            "src.audit.domain.x__mutmut_3: timeout",
            "src.audit.domain.x__mutmut_4: survived",
        ]
    )
    assert check_mutation_score.parse_mutmut_results_text(per_line) == (2, 1, 1, 0)
    report = check_mutation_score.evaluate_mutation_gate(killed=2, survived=1, timeout=1)
    assert report.score_pct == 75.0
    assert report.passed is False

    summary = "killed=8, survived=2, timeout=0"
    assert check_mutation_score.parse_mutmut_results_text(summary) == (8, 2, 0, 0)
    assert check_mutation_score.evaluate_mutation_gate(killed=8, survived=2).passed is True


@given(
    st.integers(min_value=0, max_value=500),
    st.integers(min_value=0, max_value=500),
    st.integers(min_value=0, max_value=500),
)
def test_property_mutation_score_bounds_and_threshold(
    killed: int, survived: int, timeout: int
) -> None:
    score = check_mutation_score.compute_mutation_score(killed, survived, timeout=timeout)
    assert 0.0 <= score <= 100.0
    report = check_mutation_score.evaluate_mutation_gate(
        killed=killed, survived=survived, timeout=timeout, min_score=80.0
    )
    assert report.passed is (score >= 80.0)


def test_require_mutants_fails_on_empty_results(tmp_path: Path) -> None:
    empty_file = tmp_path / "mutmut-results.txt"
    empty_file.write_text("", encoding="utf-8")
    assert check_mutation_score.main(["--results-file", str(empty_file), "--min-score", "80"]) == 0
    assert (
        check_mutation_score.main(
            ["--results-file", str(empty_file), "--min-score", "80", "--require-mutants"]
        )
        == 1
    )

    populated_file = tmp_path / "mutmut-results-ok.txt"
    populated_file.write_text("src.audit.domain.x__mutmut_1: killed\n", encoding="utf-8")
    assert (
        check_mutation_score.main(
            ["--results-file", str(populated_file), "--min-score", "80", "--require-mutants"]
        )
        == 0
    )
