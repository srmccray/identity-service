import test from "node:test";
import assert from "node:assert/strict";
import * as cdk from "aws-cdk-lib";
import { Annotations, Match, Template } from "aws-cdk-lib/assertions";
import { AwsSolutionsChecks, NagSuppressions } from "cdk-nag";
import {
  AUTH_ROUTE_THROTTLES,
  IdentityServiceStack,
} from "../lib/identity-service-stack";
import { assertPreflightRoleReadOnly } from "./preflight-role-assertions";

function buildStack(
  overrides: Partial<{
    certificateArn: string;
    hostedZoneId: string;
    sesSourceEmail: string;
    alertEmail: string;
  }> = {}
): Template {
  const app = new cdk.App();
  const stack = new IdentityServiceStack(app, "TestIdentityServiceStack", {
    domainName: "auth.stephenmccray.com",
    hostedZoneName: "stephenmccray.com",
    githubRepo: "srmccray/identity-service",
    allowedAppOrigins: ["https://movies.stephenmccray.com"],
    ssmParameterPrefix: "/identity-service/prod/",
    env: { account: "111122223333", region: "us-east-1" },
    ...overrides,
  });
  return Template.fromStack(stack);
}

const defaultTemplate = buildStack();
const customDomainTemplate = buildStack({
  certificateArn:
    "arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000",
  sesSourceEmail: "noreply@stephenmccray.com",
  alertEmail: "ops@stephenmccray.com",
});

test("Lambda uses ARM64 container image, ECR lifecycle rule, 512 MB, X-Ray, live alias, and zero secrets", () => {
  defaultTemplate.hasResourceProperties("AWS::ECR::Repository", {
    RepositoryName: "identity-service-api",
    ImageScanningConfiguration: { ScanOnPush: true },
  });
  const repos = defaultTemplate.findResources("AWS::ECR::Repository");
  const apiRepo = Object.values(repos)[0];
  assert.ok(apiRepo, "Expected ECR repository resource");
  const lifecycleText = String(
    apiRepo.Properties?.LifecyclePolicy?.LifecyclePolicyText ?? ""
  );
  assert.ok(
    lifecycleText.includes('"countNumber":10'),
    "ECR lifecycle policy must retain latest 10 images"
  );
  const repoPolicyJson = JSON.stringify(
    apiRepo.Properties?.RepositoryPolicyText ?? {}
  );
  assert.ok(
    repoPolicyJson.includes("lambda.amazonaws.com"),
    "ECR repository policy must allow lambda.amazonaws.com"
  );
  assert.ok(
    repoPolicyJson.includes("ecr:BatchGetImage") &&
      repoPolicyJson.includes("ecr:GetDownloadUrlForLayer"),
    "ECR repository policy must grant Lambda pull actions"
  );

  defaultTemplate.hasResourceProperties("AWS::Lambda::Function", {
    PackageType: "Image",
    Architectures: ["arm64"],
    MemorySize: 512,
    TracingConfig: { Mode: "Active" },
  });

  const functions = defaultTemplate.findResources("AWS::Lambda::Function");
  const apiFn = Object.values(functions).find(
    (res) => res.Properties?.FunctionName === "identity-service-api-img"
  );
  assert.ok(apiFn, "Expected identity-service-api-img container Lambda function");
  const envVars = apiFn.Properties?.Environment?.Variables ?? {};
  for (const forbidden of [
    "DATABASE_URL",
    "ADMIN_API_KEY",
    "ED25519_SIGNING_KEYS_JSON",
    "GOOGLE_CLIENT_SECRET",
    "SECRET_KEY",
  ]) {
    assert.equal(
      Object.prototype.hasOwnProperty.call(envVars, forbidden),
      false,
      `Lambda env must not contain secret ${forbidden}`
    );
  }

  defaultTemplate.hasResourceProperties("AWS::Lambda::Alias", {
    Name: "live",
  });
  defaultTemplate.hasOutput("LambdaAliasName", { Value: "live" });
  defaultTemplate.hasOutput("EcrRepositoryUri", Match.anyValue());
  defaultTemplate.hasOutput("LambdaFunctionName", Match.anyValue());
  // Output keys read by deploy.yml (reusable-deploy-serverless *-output-key inputs).
  for (const key of ["PortalBucketName", "DistributionId", "CustomDomainUrl", "HttpApiUrl", "DeployRoleArn", "PreflightRoleArn", "DistributionDomainName"]) {
    defaultTemplate.hasOutput(key, Match.anyValue());
  }
});

test("HTTP API has no CORS preflight configuration", () => {
  const apis = defaultTemplate.findResources("AWS::ApiGatewayV2::Api");
  assert.equal(Object.keys(apis).length, 1);
  for (const api of Object.values(apis)) {
    assert.equal(api.Properties?.CorsConfiguration, undefined);
  }
});

test("API Gateway stage sets PascalCase RouteSettings and depends on all throttled routes", () => {
  const routes = defaultTemplate.findResources("AWS::ApiGatewayV2::Route");
  const stages = defaultTemplate.findResources("AWS::ApiGatewayV2::Stage");
  const stageEntry = Object.values(stages)[0];
  assert.ok(stageEntry, "Expected default API Gateway v2 stage");

  const routeSettings = stageEntry.Properties?.RouteSettings ?? {};
  const dependsOn = new Set<string>(stageEntry.DependsOn ?? []);

  for (const [routeKey, limits] of Object.entries(AUTH_ROUTE_THROTTLES)) {
    assert.deepEqual(routeSettings[routeKey], {
      ThrottlingRateLimit: limits.rateLimit,
      ThrottlingBurstLimit: limits.burstLimit,
    });
    const routeLogicalId = Object.entries(routes).find(
      ([, res]) => res.Properties?.RouteKey === routeKey
    )?.[0];
    assert.ok(routeLogicalId, `Expected explicit Route resource for ${routeKey}`);
    assert.equal(
      dependsOn.has(routeLogicalId),
      true,
      `Stage must DependsOn route ${routeKey} (${routeLogicalId})`
    );
  }
});

test("CloudFront caches .well-known/*, isolates SPA rewrite, omits CustomErrorResponses, and wires custom TLS", () => {
  const dists = defaultTemplate.findResources("AWS::CloudFront::Distribution");
  const distConfig = Object.values(dists)[0].Properties?.DistributionConfig;
  assert.ok(distConfig, "Expected CloudFront DistributionConfig");
  assert.equal(distConfig.CustomErrorResponses, undefined);
  assert.ok(
    distConfig.DefaultCacheBehavior?.FunctionAssociations?.length > 0,
    "Default behavior should attach SPA rewrite function"
  );

  const behaviors = new Map<string, Record<string, unknown>>(
    (distConfig.CacheBehaviors ?? []).map((b: Record<string, unknown>) => [
      String(b.PathPattern),
      b,
    ])
  );
  for (const pattern of [
    "/.well-known/*",
    "/v1/*",
    "/oauth/*",
    "/healthz",
    "/openapi.json",
  ]) {
    assert.ok(behaviors.has(pattern), `Missing behavior for ${pattern}`);
    assert.equal(behaviors.get(pattern)?.FunctionAssociations, undefined);
  }

  defaultTemplate.resourceCountIs(
    "AWS::CloudFront::OriginAccessControl",
    1
  );

  customDomainTemplate.hasResourceProperties("AWS::CloudFront::Distribution", {
    DistributionConfig: Match.objectLike({
      Aliases: ["auth.stephenmccray.com"],
      ViewerCertificate: Match.objectLike({
        AcmCertificateArn:
          "arn:aws:acm:us-east-1:111122223333:certificate/00000000-0000-0000-0000-000000000000",
      }),
    }),
  });
});

test("IAM roles enforce OIDC sub patterns, SSM/SES access, alias permissions, and alarms", () => {
  defaultTemplate.hasResourceProperties("AWS::IAM::Role", {
    RoleName: "identity-service-deploy",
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

  const policies = defaultTemplate.findResources("AWS::IAM::Policy");
  const allActions = new Set<string>();
  for (const policy of Object.values(policies)) {
    for (const stmt of policy.Properties?.PolicyDocument?.Statement ?? []) {
      const actions = Array.isArray(stmt.Action) ? stmt.Action : [stmt.Action];
      for (const action of actions) allActions.add(String(action));
    }
  }
  for (const required of [
    "ssm:GetParametersByPath",
    "ssm:GetParameters",
    "ssm:GetParameter",
    "ses:SendEmail",
    "ses:SendRawEmail",
    "lambda:PublishVersion",
    "lambda:GetAlias",
    "lambda:UpdateAlias",
    "lambda:CreateAlias",
    "cloudformation:DescribeStacks",
    "ecr:GetAuthorizationToken",
    "ecr:BatchCheckLayerAvailability",
    "ecr:PutImage",
    "ecr:InitiateLayerUpload",
    "ecr:UploadLayerPart",
    "ecr:CompleteLayerUpload",
    "ecr:BatchGetImage",
    "ecr:GetDownloadUrlForLayer",
    "ecr:GetRepositoryPolicy",
    "ecr:SetRepositoryPolicy",
  ]) {
    assert.ok(allActions.has(required), `Missing IAM action ${required}`);
  }

  const alarms = defaultTemplate.findResources("AWS::CloudWatch::Alarm");
  assert.ok(Object.keys(alarms).length >= 1, "Expected CloudWatch alarms");
});

test("Staging stage synthesizes isolated resource names without colliding with prod", () => {
  const app = new cdk.App();
  const stagingStack = new IdentityServiceStack(
    app,
    "TestIdentityServiceStack-staging",
    {
      stage: "staging",
      domainName: "auth-staging.stephenmccray.com",
      hostedZoneName: "stephenmccray.com",
      githubRepo: "srmccray/identity-service",
      allowedAppOrigins: ["https://auth-staging.stephenmccray.com"],
      ssmParameterPrefix: "/identity-service/staging/",
      env: { account: "111122223333", region: "us-east-1" },
    }
  );
  const stagingTpl = Template.fromStack(stagingStack);
  stagingTpl.hasResourceProperties("AWS::ECR::Repository", {
    RepositoryName: "identity-service-api-staging",
  });
  stagingTpl.hasResourceProperties("AWS::Lambda::Function", {
    FunctionName: "identity-service-api-img-staging",
  });
  stagingTpl.hasResourceProperties("AWS::IAM::Role", {
    RoleName: "identity-service-deploy-staging",
  });
  stagingTpl.hasResourceProperties("AWS::IAM::Role", {
    RoleName: "identity-service-preflight-staging",
  });
});

test("GitHubActionsPreflightRole grants strictly read-only permissions and exports PreflightRoleArn", () => {
  assertPreflightRoleReadOnly(defaultTemplate);
});

test("PortalBucket and Monitoring alarm topic enforce TLS-only resource policies", () => {
  const hasSecureTransportDeny = (
    resources: Record<string, Record<string, unknown>>
  ): boolean => {
    for (const res of Object.values(resources)) {
      const props = res.Properties as Record<string, unknown> | undefined;
      const doc = props?.PolicyDocument as Record<string, unknown> | undefined;
      const stmts = (doc?.Statement ?? []) as Array<Record<string, unknown>>;
      for (const stmt of stmts) {
        const cond = stmt.Condition as Record<string, Record<string, unknown>> | undefined;
        if (
          stmt.Effect === "Deny" &&
          String(cond?.Bool?.["aws:SecureTransport"]) === "false"
        ) {
          return true;
        }
      }
    }
    return false;
  };

  assert.equal(
    hasSecureTransportDeny(defaultTemplate.findResources("AWS::S3::BucketPolicy")),
    true,
    "PortalBucket policy must deny non-TLS (aws:SecureTransport=false) requests"
  );
  assert.equal(
    hasSecureTransportDeny(defaultTemplate.findResources("AWS::SNS::TopicPolicy")),
    true,
    "Monitoring alarm topic policy must deny non-TLS (aws:SecureTransport=false) requests"
  );
});

test("cdk-nag AwsSolutionsChecks reports zero unsuppressed errors", () => {
  const app = new cdk.App();
  const stack = new IdentityServiceStack(app, "NagIdentityServiceStack", {
    domainName: "auth.stephenmccray.com",
    hostedZoneName: "stephenmccray.com",
    githubRepo: "srmccray/identity-service",
    allowedAppOrigins: ["https://movies.stephenmccray.com"],
    ssmParameterPrefix: "/identity-service/prod/",
    env: { account: "111122223333", region: "us-east-1" },
  });
  NagSuppressions.addStackSuppressions(stack, [
    { id: "AwsSolutions-S1", reason: "Low-cost static SPA bucket fronted by CloudFront OAC." },
    { id: "AwsSolutions-IAM4", reason: "AWS managed basic Lambda execution role is standard." },
    { id: "AwsSolutions-IAM5", reason: "Scoped prefix wildcards required for SSM path, SES identities, and CDK/ECR actions." },
    { id: "AwsSolutions-APIG4", reason: "Public OIDC/auth HTTP API handles auth at the application layer." },
    { id: "AwsSolutions-APIG1", reason: "Access logging omitted to keep near-$0 serverless baseline." },
    { id: "AwsSolutions-CFR1", reason: "Global OIDC/auth endpoint without geo-restrictions." },
    { id: "AwsSolutions-CFR2", reason: "AWS WAF omitted to keep near-$0 serverless baseline; API Gateway throttles auth routes." },
    { id: "AwsSolutions-CFR3", reason: "CloudFront access logging omitted to keep near-$0 serverless baseline." },
    { id: "AwsSolutions-CFR4", reason: "Default CloudFront cert applies only when custom ACM certificateArn is omitted." },
    { id: "AwsSolutions-SNS2", reason: "Alarms topic carries non-sensitive operational alerts only." },
    { id: "AwsSolutions-L1", reason: "CDK custom resource provider runtimes (logRetention/autoDeleteObjects) are CDK-managed." },
  ]);
  cdk.Aspects.of(stack).add(new AwsSolutionsChecks({ verbose: true }));
  const errors = Annotations.fromStack(stack).findError(
    "*",
    Match.stringLikeRegexp("AwsSolutions-.*")
  );
  assert.equal(
    errors.length,
    0,
    `Unexpected cdk-nag errors:\n${errors.map((e) => `${e.id}: ${e.entry.data}`).join("\n")}`
  );
});
