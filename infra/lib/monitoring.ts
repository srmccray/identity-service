import * as cdk from "aws-cdk-lib";
import * as apigatewayv2 from "aws-cdk-lib/aws-apigatewayv2";
import * as cloudwatch from "aws-cdk-lib/aws-cloudwatch";
import * as cloudwatchActions from "aws-cdk-lib/aws-cloudwatch-actions";
import * as lambda from "aws-cdk-lib/aws-lambda";
import * as sns from "aws-cdk-lib/aws-sns";
import * as snsSubscriptions from "aws-cdk-lib/aws-sns-subscriptions";
import { Construct } from "constructs";

export interface ApiMonitoringProps {
  apiFunction: lambda.IFunction;
  httpApi: apigatewayv2.HttpApi;
  alertEmail?: string;
}

export class ApiMonitoring extends Construct {
  public readonly topic: sns.Topic;

  constructor(scope: Construct, id: string, props: ApiMonitoringProps) {
    super(scope, id);

    this.topic = new sns.Topic(this, "AlertsTopic", {
      topicName: "identity-service-alarms",
    });
    if (props.alertEmail) {
      this.topic.addSubscription(
        new snsSubscriptions.EmailSubscription(props.alertEmail)
      );
    }

    const alarmAction = new cloudwatchActions.SnsAction(this.topic);
    const period = cdk.Duration.minutes(5);

    const lambdaErrors = new cloudwatch.Alarm(this, "LambdaErrorsAlarm", {
      alarmName: "identity-service-lambda-errors",
      metric: props.apiFunction.metricErrors({ period }),
      threshold: 1,
      evaluationPeriods: 1,
      treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING,
    });
    lambdaErrors.addAlarmAction(alarmAction);

    const lambdaThrottles = new cloudwatch.Alarm(this, "LambdaThrottlesAlarm", {
      alarmName: "identity-service-lambda-throttles",
      metric: props.apiFunction.metricThrottles({ period }),
      threshold: 1,
      evaluationPeriods: 1,
      treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING,
    });
    lambdaThrottles.addAlarmAction(alarmAction);

    const alarmPrefix = "identity-service";
    const lambdaDurationP95 = new cloudwatch.Alarm(
      this,
      "LambdaDurationP95Alarm",
      {
        alarmName: `${alarmPrefix}-lambda-duration-p95`,
        metric: props.apiFunction.metricDuration({
          period,
          statistic: "p95",
        }),
        threshold: 20_000,
        evaluationPeriods: 1,
        treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING,
      }
    );
    lambdaDurationP95.addAlarmAction(alarmAction);

    const api5xx = new cloudwatch.Alarm(this, "HttpApi5xxAlarm", {
      alarmName: "identity-service-api-5xx",
      metric: new cloudwatch.Metric({
        namespace: "AWS/ApiGateway",
        metricName: "5XXError",
        dimensionsMap: { ApiId: props.httpApi.apiId },
        period,
        statistic: "Sum",
      }),
      threshold: 5,
      evaluationPeriods: 1,
      treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING,
    });
    api5xx.addAlarmAction(alarmAction);
  }
}
