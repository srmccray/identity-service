"""Unit and Hypothesis tests for platform_ci.specops_guard.mutation_gate (TASK-0048, TASK-0077)."""

from __future__ import annotations

from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st
from platform_ci.cli.main import main
from platform_ci.specops_guard import (
    compute_mutation_score,
    evaluate_mutation_gate,
    parse_mutmut_results_text,
)


def test_parse_mutmut_results_supports_lines_and_summary() -> None:
    per_line = "\n".join(
        [
            "src.audit.domain.x__mutmut_1: killed",
            "src.audit.domain.x__mutmut_2: killed",
            "src.audit.domain.x__mutmut_3: timeout",
            "src.audit.domain.x__mutmut_4: survived",
        ]
    )
    assert parse_mutmut_results_text(per_line) == {
        "killed": 2,
        "timeout": 1,
        "survived": 1,
        "suspicious": 0,
    }
    report = evaluate_mutation_gate(killed=2, survived=1, timeout=1)
    assert report.score == 75.0
    assert report.passed is False

    assert evaluate_mutation_gate(killed=8, survived=2, timeout=0).passed is True


@given(
    st.integers(min_value=0, max_value=500),
    st.integers(min_value=0, max_value=500),
    st.integers(min_value=0, max_value=500),
)
def test_property_mutation_score_bounds_and_threshold(
    killed: int, survived: int, timeout: int
) -> None:
    score = compute_mutation_score(killed=killed, timeout=timeout, survived=survived)
    assert 0.0 <= score <= 100.0
    report = evaluate_mutation_gate(
        killed=killed, survived=survived, timeout=timeout, min_score=80.0
    )
    assert report.passed is (score >= 80.0)


def test_require_mutants_fails_on_empty_results(tmp_path: Path) -> None:
    empty_file = tmp_path / "mutmut-results.txt"
    empty_file.write_text("", encoding="utf-8")
    assert main(["mutation-gate", "--results-file", str(empty_file), "--min-score", "80"]) == 0
    assert (
        main(
            [
                "mutation-gate",
                "--results-file",
                str(empty_file),
                "--min-score",
                "80",
                "--require-mutants",
            ]
        )
        == 1
    )

    populated_file = tmp_path / "mutmut-results-ok.txt"
    populated_file.write_text("src.audit.domain.x__mutmut_1: killed\n", encoding="utf-8")
    assert (
        main(
            [
                "mutation-gate",
                "--results-file",
                str(populated_file),
                "--min-score",
                "80",
                "--require-mutants",
            ]
        )
        == 0
    )
