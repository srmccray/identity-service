import * as path from "node:path";
import * as cdk from "aws-cdk-lib";
import * as apigatewayv2 from "aws-cdk-lib/aws-apigatewayv2";
import * as cloudfront from "aws-cdk-lib/aws-cloudfront";
import * as iam from "aws-cdk-lib/aws-iam";
import * as lambda from "aws-cdk-lib/aws-lambda";
import * as logs from "aws-cdk-lib/aws-logs";
import * as s3 from "aws-cdk-lib/aws-s3";
import { Construct } from "constructs";
import { attachAliasRecords, resolveCustomDomain } from "./domain";
import { ApiMonitoring } from "./monitoring";

export interface IdentityServiceStackProps extends cdk.StackProps {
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

export const AUTH_ROUTE_THROTTLES: Record<
  string,
  { rateLimit: number; burstLimit: number }
> = {
  "POST /v1/auth/login": { rateLimit: 5, burstLimit: 10 },
  "POST /v1/auth/password-reset/request": { rateLimit: 2, burstLimit: 5 },
  "POST /oauth/token": { rateLimit: 10, burstLimit: 20 },
  "GET /v1/auth/google/login": { rateLimit: 5, burstLimit: 10 },
  "GET /v1/auth/google/callback": { rateLimit: 5, burstLimit: 10 },
};

export const SPA_REWRITE_CODE = [
  "function handler(event) {",
  "  var request = event.request;",
  "  var uri = request.uri;",
  "  if (uri === '/' || uri.indexOf('.') === -1) {",
  "    request.uri = '/index.html';",
  "  }",
  "  return request;",
  "}",
].join("\n");

export class IdentityServiceStack extends cdk.Stack {
  public readonly portalBucket: s3.Bucket;
  public readonly apiFunction: lambda.Function;
  public readonly httpApi: apigatewayv2.HttpApi;
  public readonly distribution: cloudfront.Distribution;

  constructor(scope: Construct, id: string, props: IdentityServiceStackProps) {
    super(scope, id, props);

    this.portalBucket = new s3.Bucket(this, "PortalBucket", {
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.S3_MANAGED,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
    });

    this.apiFunction = new lambda.Function(this, "ApiFunction", {
      functionName: "identity-service-api",
      runtime: lambda.Runtime.PYTHON_3_13,
      architecture: lambda.Architecture.ARM_64,
      handler: "lambda_handler.handler",
      memorySize: 256,
      timeout: cdk.Duration.seconds(30),
      tracing: lambda.Tracing.ACTIVE,
      logRetention: logs.RetentionDays.ONE_MONTH,
      ...(props.reservedConcurrentExecutions !== undefined
        ? { reservedConcurrentExecutions: props.reservedConcurrentExecutions }
        : {}),
      code: lambda.Code.fromAsset(path.join(__dirname, "../.."), {
        exclude: [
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
        ],
      }),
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
        resources: [
          `arn:aws:ses:${this.region}:${this.account}:identity/*`,
        ],
      })
    );

    const lambdaIntegration = new cdk.aws_apigatewayv2_integrations.HttpLambdaIntegration(
      "LambdaIntegration",
      this.apiFunction
    );
    this.httpApi = new apigatewayv2.HttpApi(this, "HttpApi", {
      apiName: "identity-service-api",
      corsPreflight: undefined,
      defaultIntegration: lambdaIntegration,
    });

    const throttledRoutes: apigatewayv2.HttpRoute[] = [];
    for (const routeKey of Object.keys(AUTH_ROUTE_THROTTLES)) {
      const [methodName, routePath] = routeKey.split(" ", 2);
      const httpMethod =
        apigatewayv2.HttpMethod[
          methodName as keyof typeof apigatewayv2.HttpMethod
        ];
      throttledRoutes.push(
        ...this.httpApi.addRoutes({
          path: routePath,
          methods: [httpMethod],
          integration: lambdaIntegration,
        })
      );
    }

    const defaultStage = this.httpApi.defaultStage?.node
      .defaultChild as apigatewayv2.CfnStage;
    if (defaultStage) {
      for (const route of throttledRoutes) {
        const cfnRoute = route.node.defaultChild as cdk.CfnResource;
        if (cfnRoute) {
          defaultStage.addDependency(cfnRoute);
        }
      }
      defaultStage.defaultRouteSettings = {
        throttlingRateLimit: 100,
        throttlingBurstLimit: 200,
      };
      defaultStage.routeSettings = Object.fromEntries(
        Object.entries(AUTH_ROUTE_THROTTLES).map(([routeKey, limits]) => [
          routeKey,
          {
            ThrottlingRateLimit: limits.rateLimit,
            ThrottlingBurstLimit: limits.burstLimit,
          },
        ])
      );
    }

    const oac = new cloudfront.S3OriginAccessControl(this, "PortalOAC", {
      signing: cloudfront.Signing.SIGV4_ALWAYS,
    });
    const portalOrigin = cdk.aws_cloudfront_origins.S3BucketOrigin.withOriginAccessControl(
      this.portalBucket,
      { originAccessControl: oac }
    );
    const apiOrigin = new cdk.aws_cloudfront_origins.HttpOrigin(
      `${this.httpApi.httpApiId}.execute-api.${this.region}.amazonaws.com`
    );

    const spaRewriteFn = new cloudfront.Function(this, "SpaRewriteFunction", {
      code: cloudfront.FunctionCode.fromInline(SPA_REWRITE_CODE),
    });

    const jwksCachePolicy = new cloudfront.CachePolicy(
      this,
      "JwksEdgeCachePolicy",
      {
        minTtl: cdk.Duration.seconds(60),
        defaultTtl: cdk.Duration.seconds(300),
        maxTtl: cdk.Duration.seconds(3600),
        enableAcceptEncodingGzip: true,
        enableAcceptEncodingBrotli: true,
      }
    );

    const uncachedApiBehavior: cloudfront.BehaviorOptions = {
      origin: apiOrigin,
      viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
      allowedMethods: cloudfront.AllowedMethods.ALLOW_ALL,
      cachePolicy: cloudfront.CachePolicy.CACHING_DISABLED,
      originRequestPolicy:
        cloudfront.OriginRequestPolicy.ALL_VIEWER_EXCEPT_HOST_HEADER,
    };

    const domainRouting = resolveCustomDomain(this, {
      domainName: props.domainName,
      hostedZoneName: props.hostedZoneName,
      certificateArn: props.certificateArn,
      hostedZoneId: props.hostedZoneId,
    });

    this.distribution = new cloudfront.Distribution(this, "Distribution", {
      defaultRootObject: "index.html",
      domainNames: domainRouting.domainNames,
      certificate: domainRouting.certificate,
      defaultBehavior: {
        origin: portalOrigin,
        viewerProtocolPolicy:
          cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
        cachePolicy: cloudfront.CachePolicy.CACHING_OPTIMIZED,
        functionAssociations: [
          {
            function: spaRewriteFn,
            eventType: cloudfront.FunctionEventType.VIEWER_REQUEST,
          },
        ],
      },
      additionalBehaviors: {
        "/.well-known/*": {
          origin: apiOrigin,
          viewerProtocolPolicy:
            cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
          allowedMethods: cloudfront.AllowedMethods.ALLOW_GET_HEAD_OPTIONS,
          cachePolicy: jwksCachePolicy,
        },
        "/v1/*": uncachedApiBehavior,
        "/oauth/*": uncachedApiBehavior,
        "/healthz": uncachedApiBehavior,
        "/openapi.json": uncachedApiBehavior,
      },
    });

    attachAliasRecords(
      this,
      this.distribution,
      props.domainName,
      domainRouting.hostedZone
    );

    const githubOidcProvider =
      iam.OpenIdConnectProvider.fromOpenIdConnectProviderArn(
        this,
        "GitHubOidcProvider",
        `arn:aws:iam::${this.account}:oidc-provider/token.actions.githubusercontent.com`
      );

    const [githubOwner, githubRepoName] = props.githubRepo.split("/", 2);
    const deployRole = new iam.Role(this, "GitHubActionsDeployRole", {
      roleName: "identity-service-deploy",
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
    this.portalBucket.grantReadWrite(deployRole);
    deployRole.addToPolicy(
      new iam.PolicyStatement({
        actions: ["cloudfront:CreateInvalidation"],
        resources: [
          `arn:aws:cloudfront::${this.account}:distribution/${this.distribution.distributionId}`,
        ],
      })
    );
    deployRole.addToPolicy(
      new iam.PolicyStatement({
        actions: [
          "lambda:UpdateFunctionCode",
          "lambda:GetFunction",
          "lambda:GetFunctionConfiguration",
        ],
        resources: [this.apiFunction.functionArn],
      })
    );
    deployRole.addToPolicy(
      new iam.PolicyStatement({
        actions: ["ssm:GetParameter", "ssm:GetParametersByPath"],
        resources: [
          `arn:aws:ssm:${this.region}:${this.account}:parameter/${cleanPrefix}/*`,
        ],
      })
    );
    deployRole.addToPolicy(
      new iam.PolicyStatement({
        actions: ["sts:AssumeRole"],
        resources: [`arn:aws:iam::${this.account}:role/cdk-*`],
      })
    );
    deployRole.addToPolicy(
      new iam.PolicyStatement({
        actions: ["cloudformation:DescribeStacks"],
        resources: [
          `arn:aws:cloudformation:${this.region}:${this.account}:stack/${this.stackName}/*`,
        ],
      })
    );

    new ApiMonitoring(this, "Monitoring", {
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
    new cdk.CfnOutput(this, "LambdaFunctionName", {
      value: this.apiFunction.functionName,
    });
    new cdk.CfnOutput(this, "HttpApiUrl", {
      value: this.httpApi.apiEndpoint,
    });
    new cdk.CfnOutput(this, "DeployRoleArn", {
      value: deployRole.roleArn,
    });
  }
}
