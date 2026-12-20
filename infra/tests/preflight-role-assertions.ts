import assert from "node:assert/strict";
import { Match, Template } from "aws-cdk-lib/assertions";

const FORBIDDEN_WRITE_PREFIXES = [
  "s3:Put",
  "s3:Delete",
  "ecr:Put",
  "ecr:Complete",
  "lambda:Update",
  "lambda:Publish",
  "ssm:Put",
  "cloudfront:CreateInvalidation",
  "iam:Put",
  "iam:Attach",
  "iam:Create",
];

const REQUIRED_READ_ONLY_ACTIONS = [
  "cloudformation:DescribeStacks",
  "cloudformation:GetTemplate",
  "iam:SimulatePrincipalPolicy",
  "iam:GetRole",
  "iam:ListRolePolicies",
  "iam:ListAttachedRolePolicies",
  "iam:GetPolicy",
  "iam:GetPolicyVersion",
  "sts:AssumeRole",
];

export function assertPreflightRoleReadOnly(template: Template): void {
  template.hasResourceProperties("AWS::IAM::Role", {
    RoleName: "identity-service-preflight",
    AssumeRolePolicyDocument: {
      Statement: Match.arrayWith([
        Match.objectLike({
          Action: "sts:AssumeRoleWithWebIdentity",
          Condition: Match.objectLike({
            StringEquals: {
              "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
            },
            StringLike: {
              "token.actions.githubusercontent.com:sub": [
                "repo:srmccray/identity-service:*",
                "repo:srmccray@*/identity-service@*:*",
              ],
            },
          }),
        }),
      ]),
    },
  });
  template.hasOutput("PreflightRoleArn", Match.anyValue());

  const roles = template.findResources("AWS::IAM::Role");
  const preflightLogicalId = Object.entries(roles).find(
    ([, res]) => res.Properties?.RoleName === "identity-service-preflight"
  )?.[0];
  assert.ok(preflightLogicalId, "Expected identity-service-preflight role");

  const policies = template.findResources("AWS::IAM::Policy");
  const attachedStatements: Array<Record<string, unknown>> = [];
  for (const policy of Object.values(policies)) {
    const roleRefs = policy.Properties?.Roles ?? [];
    if (roleRefs.some((r: Record<string, unknown>) => r.Ref === preflightLogicalId)) {
      attachedStatements.push(...(policy.Properties?.PolicyDocument?.Statement ?? []));
    }
  }
  assert.ok(attachedStatements.length > 0, "Expected policy attached to GitHubActionsPreflightRole");

  const preflightActions = new Set<string>();
  for (const stmt of attachedStatements) {
    const actions = Array.isArray(stmt.Action) ? stmt.Action : [stmt.Action];
    const resources = Array.isArray(stmt.Resource) ? stmt.Resource : [stmt.Resource];
    for (const action of actions) {
      const name = String(action);
      preflightActions.add(name);
      for (const prefix of FORBIDDEN_WRITE_PREFIXES) {
        assert.equal(name.startsWith(prefix), false, `Preflight role must not grant write action ${name}`);
      }
      if (name === "sts:AssumeRole") {
        for (const res of resources) {
          assert.ok(String(res).includes("lookup-role"), `Preflight sts:AssumeRole must only target lookup roles, got ${String(res)}`);
        }
      }
      if (name === "ssm:GetParameter") {
        for (const res of resources) {
          assert.ok(String(res).includes("/cdk-bootstrap/"), `Preflight ssm:GetParameter must only target /cdk-bootstrap/*, got ${String(res)}`);
        }
      }
    }
  }
  for (const required of REQUIRED_READ_ONLY_ACTIONS) {
    assert.ok(preflightActions.has(required), `Missing preflight read-only action ${required}`);
  }
}
