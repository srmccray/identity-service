import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const infraRoot = path.resolve(__dirname, "..");

const stackSource = fs.readFileSync(
  path.join(infraRoot, "lib/identity-service-stack.ts"),
  "utf8"
);
const domainSource = fs.readFileSync(
  path.join(infraRoot, "lib/domain.ts"),
  "utf8"
);
const deployRoleSource = fs.readFileSync(
  path.join(infraRoot, "lib/deploy-role.ts"),
  "utf8"
);
const monitoringSource = fs.readFileSync(
  path.join(infraRoot, "lib/monitoring.ts"),
  "utf8"
);
const cdkConfig = JSON.parse(
  fs.readFileSync(path.join(infraRoot, "cdk.json"), "utf8")
);
const binSource = fs.readFileSync(
  path.join(infraRoot, "bin/infra.ts"),
  "utf8"
);

test("cdk.json writes synth output to dot-prefixed .cdk.out", () => {
  assert.equal(cdkConfig.output, ".cdk.out");
  assert.ok(fs.readFileSync(path.join(infraRoot, ".gitignore"), "utf8").includes(".cdk.out/"));
});

test("stack configures ARM64 container Lambda with ECR repo, SSM access, and zero secret env keys", () => {
  assert.ok(stackSource.includes("DockerImageFunction"));
  assert.ok(stackSource.includes("DockerImageCode.fromImageAsset"));
  assert.ok(stackSource.includes("Platform.LINUX_ARM64"));
  assert.ok(stackSource.includes("Architecture.ARM_64"));
  assert.ok(stackSource.includes("identity-service-api-img"));
  assert.ok(stackSource.includes("maxImageCount: 10"));
  assert.ok(stackSource.includes("EcrRepositoryUri"));
  assert.ok(stackSource.includes("memorySize: 512"));
  assert.ok(stackSource.includes("Tracing.ACTIVE"));
  assert.ok(stackSource.includes("ssm:GetParametersByPath"));
  assert.ok(stackSource.includes("ssm:GetParameters"));

  for (const forbidden of [
    "DATABASE_URL",
    "ADMIN_API_KEY",
    "ED25519_SIGNING_KEYS_JSON",
    "GOOGLE_CLIENT_SECRET",
    "SECRET_KEY",
  ]) {
    assert.equal(
      stackSource.includes(`${forbidden}:`),
      false,
      `Lambda environment must not contain secret ${forbidden}`
    );
  }
});

test("CloudFront caches .well-known/*, isolates SPA rewrite to defaultBehavior, and never rewrites API 403/404", () => {
  assert.ok(stackSource.includes('"/.well-known/*"'));
  assert.ok(stackSource.includes("JwksEdgeCachePolicy"));
  assert.ok(stackSource.includes('"/v1/*"'));
  assert.ok(stackSource.includes('"/oauth/*"'));
  assert.ok(stackSource.includes("SpaRewriteFunction"));
  assert.equal(
    stackSource.includes("errorResponses"),
    false,
    "Distribution-wide errorResponses must not rewrite API 403/404 responses to index.html"
  );
});

test("HTTP API enforces auth route throttling and monitoring defines alarms", () => {
  assert.ok(stackSource.includes("corsPreflight: undefined"));
  assert.ok(stackSource.includes("addRoutes("));
  assert.ok(stackSource.includes("addDependency("));
  assert.ok(stackSource.includes("ThrottlingRateLimit"));
  assert.ok(stackSource.includes("ThrottlingBurstLimit"));
  assert.ok(stackSource.includes("POST /v1/auth/login"));
  assert.ok(stackSource.includes("POST /oauth/token"));
  assert.ok(binSource.includes("auth.stephenmccray.com"));
  assert.ok(binSource.includes("us-east-1"));
  assert.ok(monitoringSource.includes("identity-service-alarms"));
  assert.ok(monitoringSource.includes("5XXError"));
});

test("custom domain, ACM TLS, optional Route 53 aliases, and SES/CI IAM are wired", () => {
  assert.ok(stackSource.includes("domainNames: domainRouting.domainNames"));
  assert.ok(stackSource.includes("certificate: domainRouting.certificate"));
  assert.ok(stackSource.includes("attachAliasRecords"));
  assert.ok(stackSource.includes("ses:SendEmail"));
  assert.ok(stackSource.includes("SES_SOURCE_EMAIL"));
  assert.ok(stackSource.includes('aliasName: "live"'));
  assert.ok(stackSource.includes("LambdaAliasName"));
  assert.ok(deployRoleSource.includes("ssm:GetParameter"));
  assert.ok(deployRoleSource.includes("cloudformation:DescribeStacks"));
  assert.ok(deployRoleSource.includes("lambda:UpdateAlias"));
  assert.ok(deployRoleSource.includes("grantPullPush"));
  assert.ok(stackSource.includes("DistributionDomainName"));
  assert.ok(deployRoleSource.includes("@*/"));
  assert.ok(domainSource.includes("CertificateValidation.fromDns"));
  assert.ok(domainSource.includes("CloudFrontTarget"));
  assert.ok(domainSource.includes("AaaaRecord"));
  assert.ok(binSource.includes("ACM_CERTIFICATE_ARN"));
  assert.ok(binSource.includes("HOSTED_ZONE_ID"));
});
