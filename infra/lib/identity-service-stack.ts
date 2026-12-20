import * as path from "node:path";
import * as cdk from "aws-cdk-lib";
import * as apigatewayv2 from "aws-cdk-lib/aws-apigatewayv2";
import * as cloudfront from "aws-cdk-lib/aws-cloudfront";
import * as ecr from "aws-cdk-lib/aws-ecr";
import * as ecr_assets from "aws-cdk-lib/aws-ecr-assets";
import * as iam from "aws-cdk-lib/aws-iam";
import * as lambda from "aws-cdk-lib/aws-lambda";
import * as logs from "aws-cdk-lib/aws-logs";
import * as s3 from "aws-cdk-lib/aws-s3";
import { Construct } from "constructs";
import {
  createGitHubDeployRole,
  createGitHubPreflightRole,
} from "./deploy-role";
import {
  AUTH_ROUTE_THROTTLES,
  SPA_REWRITE_CODE,
  createEdgeRouting,
} from "./edge-routing";
import { ApiMonitoring } from "./monitoring";

export { AUTH_ROUTE_THROTTLES, SPA_REWRITE_CODE };

export interface IdentityServiceStackProps extends cdk.StackProps {
  stage?: string;
  domainName: string;
  hostedZoneName: string;
  githubRepo: string;
  allowedAppOrigins: string[];
  ssmParameterPrefix: string;
  alertEmail?: string;
  certificateArn?: string;
  hostedZoneId?: string;
  sesSourceEmail?: string;
  reservedConcurrentExecutions?: number;
}

const DOCKER_ASSET_EXCLUDES = [
  "portal",
  "portal/**",
  "infra",
  "infra/**",
  "infra/.cdk.out",
  "infra/.cdk.out/**",
  "infra/node_modules",
  "infra/node_modules/**",
  "tests",
  "tests/**",
  "docs",
  "docs/**",
  "site",
  "site/**",
  "dist",
  "dist/**",
  "examples",
  "examples/**",
  "config",
  "config/**",
  "node_modules",
  "node_modules/**",
  ".venv",
  ".venv/**",
  ".worktrees",
  ".worktrees/**",
  ".git",
  ".git/**",
  ".specops",
  ".specops/**",
  ".spec-ops",
  ".spec-ops/**",
  ".pytest_cache",
  ".pytest_cache/**",
  ".hypothesis",
  ".hypothesis/**",
  ".mutmut-cache",
  ".mutmut-cache/**",
  ".cdk.out",
  ".cdk.out/**",
  ".neon",
  "*.md",
  ".env*",
  "**/__pycache__",
  "**/__pycache__/**",
];

export class IdentityServiceStack extends cdk.Stack {
  public readonly portalBucket: s3.Bucket;
  public readonly apiRepository: ecr.Repository;
  public readonly apiFunction: lambda.DockerImageFunction;
  public readonly liveAlias: lambda.Alias;
  public readonly httpApi: apigatewayv2.HttpApi;
  public readonly distribution: cloudfront.Distribution;

  constructor(scope: Construct, id: string, props: IdentityServiceStackProps) {
    super(scope, id, props);

    const stage = (props.stage || "prod").trim().toLowerCase() || "prod";
    const nameSuffix = stage === "prod" ? "" : `-${stage}`;

    this.portalBucket = new s3.Bucket(this, "PortalBucket", {
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.S3_MANAGED,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
    });

    this.apiRepository = new ecr.Repository(this, "ApiRepository", {
      repositoryName: `identity-service-api${nameSuffix}`,
      imageScanOnPush: true,
      removalPolicy: cdk.RemovalPolicy.RETAIN,
      lifecycleRules: [
        {
          maxImageCount: 10,
          description: "Retain latest 10 Lambda container images",
        },
      ],
    });

    this.apiFunction = new lambda.DockerImageFunction(this, "ApiFunction", {
      functionName: `identity-service-api-img${nameSuffix}`,
      architecture: lambda.Architecture.ARM_64,
      memorySize: 512,
      timeout: cdk.Duration.seconds(30),
      tracing: lambda.Tracing.ACTIVE,
      logRetention: logs.RetentionDays.ONE_MONTH,
      ...(props.reservedConcurrentExecutions !== undefined
        ? { reservedConcurrentExecutions: props.reservedConcurrentExecutions }
        : {}),
      code: lambda.DockerImageCode.fromImageAsset(
        path.join(__dirname, "../.."),
        {
          platform: ecr_assets.Platform.LINUX_ARM64,
          exclude: DOCKER_ASSET_EXCLUDES,
        }
      ),
      environment: {
        SSM_PARAMETER_PREFIX: props.ssmParameterPrefix,
        USE_NULL_POOL: "true",
        COOKIE_SECURE: "true",
        ISSUER: `https://${props.domainName}`,
        CORS_ORIGINS: JSON.stringify(props.allowedAppOrigins),
        ...(props.sesSourceEmail
          ? { SES_SOURCE_EMAIL: props.sesSourceEmail }
          : {}),
      },
    });

    const cleanPrefix = props.ssmParameterPrefix.replace(/^\/+|\/+$/g, "");
    this.apiFunction.addToRolePolicy(
      new iam.PolicyStatement({
        effect: iam.Effect.ALLOW,
        actions: ["ssm:GetParametersByPath", "ssm:GetParameters"],
        resources: [
          `arn:aws:ssm:${this.region}:${this.account}:parameter/${cleanPrefix}/*`,
        ],
      })
    );
    this.apiFunction.addToRolePolicy(
      new iam.PolicyStatement({
        effect: iam.Effect.ALLOW,
        actions: ["ses:SendEmail", "ses:SendRawEmail"],
        resources: [`arn:aws:ses:${this.region}:${this.account}:identity/*`],
      })
    );
    this.apiRepository.grantPull(this.apiFunction);
    this.apiRepository.addToResourcePolicy(
      new iam.PolicyStatement({
        principals: [new iam.ServicePrincipal("lambda.amazonaws.com")],
        actions: ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"],
        conditions: {
          StringLike: {
            "aws:sourceArn": `arn:aws:lambda:${this.region}:${this.account}:function:*`,
          },
        },
      })
    );

    this.liveAlias = new lambda.Alias(this, "LiveAlias", {
      aliasName: "live",
      version: this.apiFunction.currentVersion,
    });

    const edge = createEdgeRouting(this, {
      nameSuffix,
      domainName: props.domainName,
      hostedZoneName: props.hostedZoneName,
      certificateArn: props.certificateArn,
      hostedZoneId: props.hostedZoneId,
      portalBucket: this.portalBucket,
      liveAlias: this.liveAlias,
    });
    this.httpApi = edge.httpApi;
    this.distribution = edge.distribution;

    const deployRole = createGitHubDeployRole(this, {
      stage,
      account: this.account,
      region: this.region,
      stackName: this.stackName,
      githubRepo: props.githubRepo,
      cleanSsmPrefix: cleanPrefix,
      portalBucket: this.portalBucket,
      distributionId: this.distribution.distributionId,
      apiFunction: this.apiFunction,
      apiRepository: this.apiRepository,
    });

    const preflightRole = createGitHubPreflightRole(this, {
      stage,
      account: this.account,
      region: this.region,
      stackName: this.stackName,
      githubRepo: props.githubRepo,
    });

    new ApiMonitoring(this, "Monitoring", {
      stage,
      apiFunction: this.apiFunction,
      httpApi: this.httpApi,
      alertEmail: props.alertEmail,
    });

    new cdk.CfnOutput(this, "PortalBucketName", {
      value: this.portalBucket.bucketName,
    });
    new cdk.CfnOutput(this, "DistributionId", {
      value: this.distribution.distributionId,
    });
    new cdk.CfnOutput(this, "DistributionDomainName", {
      value: this.distribution.distributionDomainName,
    });
    new cdk.CfnOutput(this, "CustomDomainUrl", {
      value: `https://${props.domainName}`,
    });
    new cdk.CfnOutput(this, "EcrRepositoryUri", {
      value: this.apiRepository.repositoryUri,
    });
    new cdk.CfnOutput(this, "LambdaFunctionName", {
      value: this.apiFunction.functionName,
    });
    new cdk.CfnOutput(this, "LambdaAliasName", {
      value: this.liveAlias.aliasName,
    });
    new cdk.CfnOutput(this, "HttpApiUrl", {
      value: this.httpApi.apiEndpoint,
    });
    new cdk.CfnOutput(this, "DeployRoleArn", {
      value: deployRole.roleArn,
    });
    new cdk.CfnOutput(this, "PreflightRoleArn", {
      value: preflightRole.roleArn,
    });
  }
}
