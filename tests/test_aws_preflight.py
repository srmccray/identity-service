"""Unit and Hypothesis tests for platform_ci.aws_preflight & deploy caller (TASK-0045..0046, TASK-0077)."""

from __future__ import annotations

import string
from pathlib import Path
from typing import Any

from hypothesis import given
from hypothesis import strategies as st
from platform_ci.aws_preflight import (
    detect_cdk_diff_replacements,
    evaluate_simulation_results,
    simulate_deploy_role,
)
from platform_ci.core import AwsPreflightConfig

REPO_ROOT = Path(__file__).resolve().parent.parent
_AWS_CFG = AwsPreflightConfig(
    stack_prefix="IdentityServiceStack",
    ssm_prefix="/identity-service/prod",
    function_name="identity-service-api-img",
    ecr_repo_name="identity-service-api",
    bucket_name="portal-bucket",
    distribution_id="EDIST123",
)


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
    ok_report = simulate_deploy_role(
        "arn:aws:iam::111122223333:role/identity-service-deploy",
        _AWS_CFG,
        iam_client=_FakeIamClient(),
    )
    assert ok_report.compliant is True
    assert not ok_report.denied_actions
    assert "ecr:SetRepositoryPolicy" in ok_report.evaluated_actions
    assert "lambda:UpdateFunctionCode" in ok_report.evaluated_actions

    bad_report = simulate_deploy_role(
        "arn:aws:iam::111122223333:role/identity-service-deploy",
        _AWS_CFG,
        iam_client=_FakeIamClient(denied={"ecr:SetRepositoryPolicy"}),
    )
    assert bad_report.compliant is False
    assert [a for a, _ in bad_report.denied_actions] == ["ecr:SetRepositoryPolicy"]


def test_detect_cdk_diff_replacements_finds_destructive_lines() -> None:
    diff = "\n".join(
        [
            "Resources",
            "[~] AWS::Lambda::Function ApiFunction",
            " └─ [~] FunctionName (requires replacement)",
            "[-] AWS::Lambda::Alias LiveAlias destroy",
        ]
    )
    hits = detect_cdk_diff_replacements(diff)
    assert len(hits) == 2


def test_deploy_and_pages_workflows_are_path_scoped() -> None:
    ci_yml = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    deploy_yml = (REPO_ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    pages_yml = (REPO_ROOT / ".github" / "workflows" / "deploy-pages.yml").read_text(
        encoding="utf-8"
    )
    assert "srmccray/platform-ci/.github/workflows/reusable-deploy-serverless.yml@" in deploy_yml
    assert "stack-name: IdentityServiceStack" in deploy_yml
    assert "ssm-prefix: /identity-service/prod" in deploy_yml
    assert "stage=staging" in ci_yml
    assert "srmccray/platform-ci/.github/workflows/reusable-deploy-pages.yml@" in pages_yml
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
    decisions = {a: decision for a in actions}
    report = evaluate_simulation_results(
        "arn:aws:iam::111122223333:role/identity-service-deploy",
        decisions,
        required_actions=actions,
    )
    assert report.compliant is (decision == "allowed")
