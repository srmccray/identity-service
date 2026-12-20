import * as cdk from "aws-cdk-lib";
import { IdentityServiceStack } from "../lib/identity-service-stack";

const app = new cdk.App();
const rawStage = String(app.node.tryGetContext("stage") || "prod").trim().toLowerCase();
const stage = rawStage || "prod";
const isProd = stage === "prod";
const stackId = isProd ? "IdentityServiceStack" : `IdentityServiceStack-${stage}`;
const domainName =
  app.node.tryGetContext("domainName") ||
  (isProd ? "auth.stephenmccray.com" : `auth-${stage}.stephenmccray.com`);
const ssmParameterPrefix = `/identity-service/${stage}/`;

new IdentityServiceStack(app, stackId, {
  stage,
  domainName,
  hostedZoneName: "stephenmccray.com",
  githubRepo: "srmccray/identity-service",
  allowedAppOrigins: isProd
    ? ["https://movies.stephenmccray.com", "https://auth.stephenmccray.com"]
    : [`https://${domainName}`],
  ssmParameterPrefix,
  alertEmail:
    app.node.tryGetContext("alertEmail") ||
    process.env.ALERT_EMAIL ||
    undefined,
  certificateArn:
    app.node.tryGetContext("certificateArn") ||
    process.env.ACM_CERTIFICATE_ARN ||
    undefined,
  hostedZoneId:
    app.node.tryGetContext("hostedZoneId") ||
    process.env.HOSTED_ZONE_ID ||
    undefined,
  sesSourceEmail:
    app.node.tryGetContext("sesSourceEmail") ||
    process.env.SES_SOURCE_EMAIL ||
    undefined,
  reservedConcurrentExecutions: app.node.tryGetContext(
    "reservedConcurrentExecutions"
  )
    ? Number(app.node.tryGetContext("reservedConcurrentExecutions"))
    : undefined,
  env: {
    account: process.env.CDK_DEFAULT_ACCOUNT,
    region: "us-east-1",
  },
});
