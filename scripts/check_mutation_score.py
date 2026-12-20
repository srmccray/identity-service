"""Mutation testing score parser and >=80% threshold gate (ADR-0009, TASK-0048)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

_STATUS_LINE_RE = re.compile(r"^\s*[^:]+:\s*(killed|survived|timeout|suspicious|skipped|no tests)\b", re.IGNORECASE)
_SUMMARY_RE = re.compile(r"(killed|survived|timeout|suspicious)\s*[:=]\s*(\d+)", re.IGNORECASE)


@dataclass(frozen=True)
class MutationReport:
    """Computed mutation testing score and gate outcome."""

    killed: int
    survived: int
    timeout: int
    suspicious: int
    total_scored: int
    score_pct: float
    min_score: float
    passed: bool


def compute_mutation_score(killed: int, survived: int, timeout: int = 0) -> float:
    """Return mutation kill percentage in [0.0, 100.0] (timeout counts as killed)."""
    effective_killed = max(0, killed) + max(0, timeout)
    total = effective_killed + max(0, survived)
    if total == 0:
        return 100.0
    return round((effective_killed / total) * 100.0, 2)


def evaluate_mutation_gate(
    *,
    killed: int,
    survived: int,
    timeout: int = 0,
    suspicious: int = 0,
    min_score: float = 80.0,
) -> MutationReport:
    """Evaluate counts against min_score threshold."""
    score = compute_mutation_score(killed, survived, timeout=timeout)
    total_scored = max(0, killed) + max(0, survived) + max(0, timeout)
    return MutationReport(
        killed=max(0, killed),
        survived=max(0, survived),
        timeout=max(0, timeout),
        suspicious=max(0, suspicious),
        total_scored=total_scored,
        score_pct=score,
        min_score=min_score,
        passed=score >= min_score,
    )


def parse_mutmut_results_text(text: str) -> tuple[int, int, int, int]:
    """Parse `mutmut results` output (supports both per-mutant lines and summary counts)."""
    counts = {"killed": 0, "survived": 0, "timeout": 0, "suspicious": 0}
    per_line_hits = 0
    for line in text.splitlines():
        m_line = _STATUS_LINE_RE.match(line)
        if m_line:
            status = m_line.group(1).lower()
            if status in counts:
                counts[status] += 1
                per_line_hits += 1
    if per_line_hits > 0:
        return counts["killed"], counts["survived"], counts["timeout"], counts["suspicious"]

    for match in _SUMMARY_RE.finditer(text):
        status = match.group(1).lower()
        counts[status] += int(match.group(2))
    return counts["killed"], counts["survived"], counts["timeout"], counts["suspicious"]


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for evaluating mutation score from mutmut results output."""
    parser = argparse.ArgumentParser(description="Enforce minimum mutmut mutation kill score.")
    parser.add_argument("--results-file", type=Path, default=None)
    parser.add_argument("--min-score", type=float, default=80.0)
    parser.add_argument("--require-mutants", action="store_true")
    parser.add_argument("--json", dest="as_json", action="store_true")
    args = parser.parse_args(argv)

    raw_text = (
        args.results_file.read_text(encoding="utf-8")
        if args.results_file is not None
        else sys.stdin.read()
    )
    killed, survived, timeout, suspicious = parse_mutmut_results_text(raw_text)
    report = evaluate_mutation_gate(
        killed=killed,
        survived=survived,
        timeout=timeout,
        suspicious=suspicious,
        min_score=args.min_score,
    )
    if args.require_mutants and report.total_scored == 0:
        if args.as_json:
            payload = asdict(report)
            payload["passed"] = False
            payload["error"] = "No scored mutants found in mutmut results output."
            sys.stdout.write(json.dumps(payload, indent=2) + "\n")
        else:
            sys.stderr.write("FAIL: no scored mutants found in mutmut results output.\n")
        return 1
    if args.as_json:
        sys.stdout.write(json.dumps(asdict(report), indent=2) + "\n")
    else:
        tag = "OK" if report.passed else "FAIL"
        stream = sys.stdout if report.passed else sys.stderr
        stream.write(
            f"{tag}: mutation score {report.score_pct:.2f}% "
            f"(killed={report.killed}, timeout={report.timeout}, "
            f"survived={report.survived}, threshold={report.min_score:.2f}%)\n"
        )
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
