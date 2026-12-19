"""Unit and Hypothesis tests for PR AWS preflight & path-scoped deploys (TASK-0045, TASK-0046)."""

from __future__ import annotations

import string
import sys
from pathlib import Path
from typing import Any

from hypothesis import given
from hypothesis import strategies as st

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import simulate_deploy_iam  # noqa: E402


class _FakeIamClient:
    def __init__(self, denied: set[str] | None = None) -> None:
        self.denied = denied or set()

    def simulate_principal_policy(
        self,
        *,
        PolicySourceArn: str,
        ActionNames: list[str],
        ResourceArns: list[str] | None = None,
    ) -> dict[str, Any]:
        return {
            "EvaluationResults": [
                {
                    "EvalActionName": action,
                    "EvalDecision": "implicitDeny" if action in self.denied else "allowed",
                }
                for action in ActionNames
            ]
        }


def test_simulate_deploy_role_detects_missing_permissions() -> None:
    ok_report = simulate_deploy_iam.simulate_deploy_role(
        role_arn="arn:aws:iam::111122223333:role/identity-service-deploy",
        iam_client=_FakeIamClient(),
    )
    assert ok_report.compliant is True
    assert not ok_report.denied_actions
    assert "ecr:SetRepositoryPolicy" in ok_report.allowed_actions
    assert "lambda:UpdateFunctionCode" in ok_report.allowed_actions

    bad_report = simulate_deploy_iam.simulate_deploy_role(
        role_arn="arn:aws:iam::111122223333:role/identity-service-deploy",
        iam_client=_FakeIamClient(denied={"ecr:SetRepositoryPolicy"}),
    )
    assert bad_report.compliant is False
    assert bad_report.denied_actions == ("ecr:SetRepositoryPolicy",)


def test_detect_cdk_diff_replacements_finds_destructive_lines() -> None:
    diff = "\n".join(
        [
            "Resources",
            "[~] AWS::Lambda::Function ApiFunction",
            " └─ [~] FunctionName (requires replacement)",
            "[-] AWS::Lambda::Alias LiveAlias destroy",
        ]
    )
    hits = simulate_deploy_iam.detect_cdk_diff_replacements(diff)
    assert len(hits) == 2


def test_deploy_and_pages_workflows_are_path_scoped() -> None:
    deploy_yml = (REPO_ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    pages_yml = (REPO_ROOT / ".github" / "workflows" / "deploy-pages.yml").read_text(
        encoding="utf-8"
    )
    assert "should_deploy" in deploy_yml
    assert "run_cdk" in deploy_yml
    assert "run_alembic" in deploy_yml
    assert "run_portal" in deploy_yml
    assert "run_runtime" in deploy_yml
    assert "aws-preflight:" in deploy_yml
    assert "scripts/simulate_deploy_iam.py" in deploy_yml
    assert "stage=staging" in deploy_yml
    assert "workflow_dispatch" in pages_yml
    assert "paths:" in pages_yml


@given(
    st.lists(
        st.text(alphabet=string.ascii_lowercase + ":", min_size=3, max_size=24),
        min_size=1,
        max_size=10,
        unique=True,
    ),
    st.sampled_from(["allowed", "implicitDeny", "explicitDeny"]),
)
def test_property_simulation_compliant_iff_all_allowed(
    actions: list[str],
    decision: str,
) -> None:
    results = [{"EvalActionName": a, "EvalDecision": decision} for a in actions]
    report = simulate_deploy_iam.evaluate_simulation_results(results)
    assert report.compliant is (decision == "allowed")
