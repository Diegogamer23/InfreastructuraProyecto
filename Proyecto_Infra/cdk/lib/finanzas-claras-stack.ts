import * as path from 'node:path'
import * as cdk from 'aws-cdk-lib'
import * as cfnInclude from 'aws-cdk-lib/cloudformation-include'
import * as lambda from 'aws-cdk-lib/aws-lambda'
import * as s3Assets from 'aws-cdk-lib/aws-s3-assets'
import { Construct } from 'constructs'

const repositoryRoot = path.resolve(__dirname, '../../..')

const lambdaSources = [
  { logicalId: 'DemoFunction', source: 'transactions' },
  { logicalId: 'CardsFunction', source: 'cards' },
  { logicalId: 'BudgetsFunction', source: 'budgets' },
  { logicalId: 'DatabaseMigrationFunction', source: 'migration' },
] as const

export class FinanzasClarasStack extends cdk.Stack {
  constructor(scope: Construct, id: string, props?: cdk.StackProps) {
    super(scope, id, props)

    const includedTemplate = new cfnInclude.CfnInclude(this, 'CurrentInfrastructure', {
      templateFile: path.join(repositoryRoot, 'Proyecto_Infra', 'template.yaml'),
      preserveLogicalIds: true,
    })

    for (const { logicalId, source } of lambdaSources) {
      const asset = new s3Assets.Asset(this, `${logicalId}Code`, {
        path: path.join(repositoryRoot, 'backend', 'build', source),
        exclude: ['__pycache__', '*.pyc'],
      })

      const functionResource = includedTemplate.getResource(logicalId) as lambda.CfnFunction
      functionResource.code = {
        s3Bucket: asset.s3BucketName,
        s3Key: asset.s3ObjectKey,
      }
    }
  }
}
