import * as cdk from "aws-cdk-lib";
import * as apigatewayv2 from "aws-cdk-lib/aws-apigatewayv2";
import * as cloudfront from "aws-cdk-lib/aws-cloudfront";
import * as lambda from "aws-cdk-lib/aws-lambda";
import * as s3 from "aws-cdk-lib/aws-s3";
import { attachAliasRecords, resolveCustomDomain } from "./domain";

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

export interface EdgeRoutingProps {
  nameSuffix: string;
  domainName: string;
  hostedZoneName: string;
  certificateArn?: string;
  hostedZoneId?: string;
  portalBucket: s3.Bucket;
  liveAlias: lambda.Alias;
}

export interface EdgeRoutingResult {
  httpApi: apigatewayv2.HttpApi;
  distribution: cloudfront.Distribution;
}

/**
 * Attach HTTP API and CloudFront edge routing directly to the owning Stack
 * so all CloudFormation logical IDs remain byte-identical across refactors.
 */
export function createEdgeRouting(
  scope: cdk.Stack,
  props: EdgeRoutingProps
): EdgeRoutingResult {
  const lambdaIntegration =
    new cdk.aws_apigatewayv2_integrations.HttpLambdaIntegration(
      "LambdaIntegration",
      props.liveAlias
    );
  const httpApi = new apigatewayv2.HttpApi(scope, "HttpApi", {
    apiName: `identity-service-api${props.nameSuffix}`,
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
      ...httpApi.addRoutes({
        path: routePath,
        methods: [httpMethod],
        integration: lambdaIntegration,
      })
    );
  }

  const defaultStage = httpApi.defaultStage?.node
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

  const oac = new cloudfront.S3OriginAccessControl(scope, "PortalOAC", {
    signing: cloudfront.Signing.SIGV4_ALWAYS,
  });
  const portalOrigin =
    cdk.aws_cloudfront_origins.S3BucketOrigin.withOriginAccessControl(
      props.portalBucket,
      { originAccessControl: oac }
    );
  const apiOrigin = new cdk.aws_cloudfront_origins.HttpOrigin(
    `${httpApi.httpApiId}.execute-api.${scope.region}.amazonaws.com`
  );

  const spaRewriteFn = new cloudfront.Function(scope, "SpaRewriteFunction", {
    code: cloudfront.FunctionCode.fromInline(SPA_REWRITE_CODE),
  });

  const jwksCachePolicy = new cloudfront.CachePolicy(
    scope,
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

  const domainRouting = resolveCustomDomain(scope, {
    domainName: props.domainName,
    hostedZoneName: props.hostedZoneName,
    certificateArn: props.certificateArn,
    hostedZoneId: props.hostedZoneId,
  });

  const distribution = new cloudfront.Distribution(scope, "Distribution", {
    defaultRootObject: "index.html",
    domainNames: domainRouting.domainNames,
    certificate: domainRouting.certificate,
    defaultBehavior: {
      origin: portalOrigin,
      viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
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
        viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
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
    scope,
    distribution,
    props.domainName,
    domainRouting.hostedZone
  );

  return { httpApi, distribution };
}
