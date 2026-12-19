import * as cdk from "aws-cdk-lib";
import { IdentityServiceStack } from "../lib/identity-service-stack";

const app = new cdk.App();

new IdentityServiceStack(app, "IdentityServiceStack", {
  domainName: "auth.stephenmccray.com",
  hostedZoneName: "stephenmccray.com",
  githubRepo: "srmccray/identity-service",
  allowedAppOrigins: [
    "https://movies.stephenmccray.com",
    "https://auth.stephenmccray.com",
  ],
  ssmParameterPrefix: "/identity-service/prod/",
  alertEmail: app.node.tryGetContext("alertEmail"),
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
