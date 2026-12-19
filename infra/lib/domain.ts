import * as cdk from "aws-cdk-lib";
import * as cloudfront from "aws-cdk-lib/aws-cloudfront";
import { Construct } from "constructs";

export interface DomainResolutionInput {
  domainName: string;
  hostedZoneName: string;
  certificateArn?: string;
  hostedZoneId?: string;
}

export interface DomainRoutingConfig {
  certificate?: cdk.aws_certificatemanager.ICertificate;
  domainNames?: string[];
  hostedZone?: cdk.aws_route53.IHostedZone;
}

export function resolveCustomDomain(
  scope: Construct,
  input: DomainResolutionInput
): DomainRoutingConfig {
  const acm = cdk.aws_certificatemanager;
  const route53 = cdk.aws_route53;

  const hostedZone = input.hostedZoneId
    ? route53.HostedZone.fromHostedZoneAttributes(scope, "HostedZone", {
        hostedZoneId: input.hostedZoneId,
        zoneName: input.hostedZoneName,
      })
    : undefined;

  let certificate: cdk.aws_certificatemanager.ICertificate | undefined;
  if (input.certificateArn) {
    certificate = acm.Certificate.fromCertificateArn(
      scope,
      "DomainCertificate",
      input.certificateArn
    );
  } else if (hostedZone) {
    certificate = new acm.Certificate(scope, "DomainCertificate", {
      domainName: input.domainName,
      validation: acm.CertificateValidation.fromDns(hostedZone),
    });
  }

  return {
    certificate,
    domainNames: certificate ? [input.domainName] : undefined,
    hostedZone,
  };
}

export function attachAliasRecords(
  scope: Construct,
  distribution: cloudfront.IDistribution,
  domainName: string,
  hostedZone?: cdk.aws_route53.IHostedZone
): void {
  if (!hostedZone) {
    return;
  }
  const route53 = cdk.aws_route53;
  const targets = cdk.aws_route53_targets;
  const aliasTarget = route53.RecordTarget.fromAlias(
    new targets.CloudFrontTarget(distribution)
  );
  const recordName = domainName.endsWith(`.${hostedZone.zoneName}`)
    ? domainName.slice(0, -(hostedZone.zoneName.length + 1))
    : domainName;

  new route53.ARecord(scope, "AliasARecord", {
    zone: hostedZone,
    recordName,
    target: aliasTarget,
  });
  new route53.AaaaRecord(scope, "AliasAaaaRecord", {
    zone: hostedZone,
    recordName,
    target: aliasTarget,
  });
}
