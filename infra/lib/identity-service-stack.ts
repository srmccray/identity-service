import * as path from "node:path";
import * as cdk from "aws-cdk-lib";
import type * as apigatewayv2 from "aws-cdk-lib/aws-apigatewayv2";
import type * as cloudfront from "aws-cdk-lib/aws-cloudfront";
import type * as ecr from "aws-cdk-lib/aws-ecr";
import type * as lambda from "aws-cdk-lib/aws-lambda";
import * as logs from "aws-cdk-lib/aws-logs";
import type * as s3 from "aws-cdk-lib/aws-s3";
import {
  ApiMonitoring,
  type RouteThrottles,
  SPA_REWRITE_CODE,
  createApiRepository,
  createContainerFunction,
  createEdgeRouting,
  createGitHubDeployRole,
  createGitHubPreflightRole,
  createSiteBucket,
  dockerAssetExcludes,
  emitStandardOutputs,
  resolveStage,
} from "@srmccray/platform-cdk";
import type { Construct } from "constructs";

export { SPA_REWRITE_CODE };

const SERVICE_NAME = "identity-service";

/** Per-route `$default` stage throttles for credential and OAuth endpoints. */
export const AUTH_ROUTE_THROTTLES: RouteThrottles = {
  "POST /v1/auth/login": { rateLimit: 5, burstLimit: 10 },
  "POST /v1/auth/password-reset/request": { rateLimit: 2, burstLimit: 5 },
  "POST /oauth/token": { rateLimit: 10, burstLimit: 20 },
  "GET /v1/auth/google/login": { rateLimit: 5, burstLimit: 10 },
  "GET /v1/auth/google/callback": { rateLimit: 5, burstLimit: 10 },
};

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

/**
 * Identity Service stack, composed from SHA-pinned `@srmccray/platform-cdk`
 * factories. The `ids`, logging mode, origin strategy and legacy output keys
 * keep construct ids, physical names and outputs identical to the pre-extraction
 * stack, while `PortalBucket` and `Monitoring` use platform-cdk's default
 * TLS-only resource policies (`enforceSSL: true`).
 */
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
    const { nameSuffix } = resolveStage(stage);

    this.portalBucket = createSiteBucket(this, { id: "PortalBucket" });
    this.apiRepository = createApiRepository(this, {
      serviceName: SERVICE_NAME,
      stage,
      lambdaFunctionNamePattern: "*",
    });

    const { fn, liveAlias } = createContainerFunction(this, {
      serviceName: SERVICE_NAME,
      stage,
      // An explicit functionName is used verbatim, so carry the stage suffix here.
      functionName: `identity-service-api-img${nameSuffix}`,
      code: {
        kind: "asset",
        directory: path.join(__dirname, "../.."),
        exclude: dockerAssetExcludes("portal", "portal/**"),
      },
      repository: this.apiRepository,
      logging: { kind: "retention", retention: logs.RetentionDays.ONE_MONTH },
      reservedConcurrentExecutions: props.reservedConcurrentExecutions,
      environment: {
        SSM_PARAMETER_PREFIX: props.ssmParameterPrefix,
        USE_NULL_POOL: "true",
        COOKIE_SECURE: "true",
        ISSUER: `https://${props.domainName}`,
        CORS_ORIGINS: JSON.stringify(props.allowedAppOrigins),
        ...(props.sesSourceEmail ? { SES_SOURCE_EMAIL: props.sesSourceEmail } : {}),
      },
      ssmParameterPrefix: props.ssmParameterPrefix,
      ssmActions: ["ssm:GetParametersByPath", "ssm:GetParameters"],
      allowSesSend: true,
    });
    this.apiFunction = fn;
    this.liveAlias = liveAlias;

    const edge = createEdgeRouting(this, {
      serviceName: SERVICE_NAME,
      stage,
      siteBucket: this.portalBucket,
      apiHandler: liveAlias,
      routes: "default-integration",
      apiOriginDomain: "execute-api",
      ids: { distributionId: "Distribution", integrationId: "LambdaIntegration", explicitOacId: "PortalOAC" },
      routeThrottles: AUTH_ROUTE_THROTTLES,
      defaultRouteThrottle: { rateLimit: 100, burstLimit: 200 },
      cachedBehaviors: {
        "/.well-known/*": {
          cachePolicyId: "JwksEdgeCachePolicy",
          minTtl: cdk.Duration.seconds(60),
          defaultTtl: cdk.Duration.seconds(300),
          maxTtl: cdk.Duration.seconds(3600),
        },
      },
      uncachedPathPatterns: ["/v1/*", "/oauth/*", "/healthz", "/openapi.json"],
      domainName: props.domainName,
      hostedZoneName: props.hostedZoneName,
      hostedZoneId: props.hostedZoneId,
      certificateArn: props.certificateArn,
    });
    this.httpApi = edge.httpApi;
    this.distribution = edge.distribution;

    const roleCommon = {
      serviceName: SERVICE_NAME,
      githubRepo: props.githubRepo,
      stage,
      stackNamePattern: this.stackName,
      legacyWildcardScopes: true,
    };
    const deployRole = createGitHubDeployRole(this, {
      ...roleCommon,
      ssmParameterPrefix: props.ssmParameterPrefix,
      targets: {
        kind: "resources",
        bucket: this.portalBucket,
        repository: this.apiRepository,
        fn,
        distributionId: this.distribution.distributionId,
      },
    });
    const preflightRole = createGitHubPreflightRole(this, roleCommon);

    new ApiMonitoring(this, "Monitoring", {
      serviceName: SERVICE_NAME,
      stage,
      apiFunction: fn,
      httpApi: this.httpApi,
      alertEmail: props.alertEmail,
    });

    emitStandardOutputs(this, {
      siteBucket: this.portalBucket,
      distribution: this.distribution,
      fn,
      repository: this.apiRepository,
      httpApi: this.httpApi,
      domainName: props.domainName,
      legacyAliases: ["SiteBucketName", "DomainUrl", "HttpApiEndpoint"],
      omit: ["CloudFrontUrl"],
      extra: {
        DistributionDomainName: this.distribution.distributionDomainName,
        LambdaAliasName: liveAlias.aliasName,
        DeployRoleArn: deployRole.roleArn,
        PreflightRoleArn: preflightRole.roleArn,
      },
    });
  }
}
