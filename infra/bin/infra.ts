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
  env: {
    account: process.env.CDK_DEFAULT_ACCOUNT,
    region: "us-east-1",
  },
});
