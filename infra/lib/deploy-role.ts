import * as ecr from "aws-cdk-lib/aws-ecr";
import * as iam from "aws-cdk-lib/aws-iam";
import * as lambda from "aws-cdk-lib/aws-lambda";
import * as s3 from "aws-cdk-lib/aws-s3";
import { Construct } from "constructs";

export interface DeployRoleProps {
  stage?: string;
  account: string;
  region: string;
  stackName: string;
  githubRepo: string;
  cleanSsmPrefix: string;
  portalBucket: s3.Bucket;
  distributionId: string;
  apiFunction: lambda.IFunction;
  apiRepository: ecr.IRepository;
}

export function createGitHubDeployRole(
  scope: Construct,
  props: DeployRoleProps
): iam.Role {
  const githubOidcProvider =
    iam.OpenIdConnectProvider.fromOpenIdConnectProviderArn(
      scope,
      "GitHubOidcProvider",
      `arn:aws:iam::${props.account}:oidc-provider/token.actions.githubusercontent.com`
    );

  const [githubOwner, githubRepoName] = props.githubRepo.split("/", 2);
  const stage = (props.stage || "prod").trim().toLowerCase() || "prod";
  const nameSuffix = stage === "prod" ? "" : `-${stage}`;
  const deployRole = new iam.Role(scope, "GitHubActionsDeployRole", {
    roleName: `identity-service-deploy${nameSuffix}`,
    assumedBy: new iam.FederatedPrincipal(
      githubOidcProvider.openIdConnectProviderArn,
      {
        StringEquals: {
          "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
        },
        StringLike: {
          "token.actions.githubusercontent.com:sub": [
            `repo:${props.githubRepo}:*`,
            `repo:${githubOwner}@*/${githubRepoName}@*:*`,
          ],
        },
      },
      "sts:AssumeRoleWithWebIdentity"
    ),
  });

  props.portalBucket.grantReadWrite(deployRole);
  props.apiRepository.grantPullPush(deployRole);
  deployRole.addToPolicy(
    new iam.PolicyStatement({
      actions: ["ecr:GetRepositoryPolicy", "ecr:SetRepositoryPolicy"],
      resources: [props.apiRepository.repositoryArn],
    })
  );
  deployRole.addToPolicy(
    new iam.PolicyStatement({
      actions: ["cloudfront:CreateInvalidation"],
      resources: [
        `arn:aws:cloudfront::${props.account}:distribution/${props.distributionId}`,
      ],
    })
  );
  deployRole.addToPolicy(
    new iam.PolicyStatement({
      actions: [
        "lambda:UpdateFunctionCode",
        "lambda:GetFunction",
        "lambda:GetFunctionConfiguration",
        "lambda:PublishVersion",
        "lambda:GetAlias",
        "lambda:UpdateAlias",
        "lambda:CreateAlias",
      ],
      resources: [
        props.apiFunction.functionArn,
        `${props.apiFunction.functionArn}:*`,
      ],
    })
  );
  deployRole.addToPolicy(
    new iam.PolicyStatement({
      actions: ["ssm:GetParameter", "ssm:GetParametersByPath"],
      resources: [
        `arn:aws:ssm:${props.region}:${props.account}:parameter/${props.cleanSsmPrefix}/*`,
      ],
    })
  );
  deployRole.addToPolicy(
    new iam.PolicyStatement({
      actions: ["sts:AssumeRole"],
      resources: [`arn:aws:iam::${props.account}:role/cdk-*`],
    })
  );
  deployRole.addToPolicy(
    new iam.PolicyStatement({
      actions: ["cloudformation:DescribeStacks"],
      resources: [
        `arn:aws:cloudformation:${props.region}:${props.account}:stack/${props.stackName}/*`,
      ],
    })
  );

  return deployRole;
}
