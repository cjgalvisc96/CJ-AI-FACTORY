include "root" {
  path = find_in_parent_folders("root.hcl")
}
terraform {
  source = "${get_repo_root()}/infra-modules//pod-identity"
}

dependency "eks" {
  config_path                             = "../eks"
  mock_outputs                            = { cluster_name = "mock" }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
dependency "messaging" {
  config_path = "../messaging"
  mock_outputs = {
    event_bus_arn     = "arn:aws:events:us-east-1:000000000000:event-bus/mock"
    state_machine_arn = "arn:aws:states:us-east-1:000000000000:stateMachine:mock"
    queue_arns = { for q in ["agent-tasks-intake", "agent-tasks-spec", "agent-tasks-coding", "agent-tasks-verification",
    "agent-tasks-release", "agent-tasks-ops", "usecase-intake", "approval-requests", "ops-findings", "integration-events"] : q => "arn:aws:sqs:us-east-1:000000000000:${q}" }
  }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
dependency "data" {
  config_path = "../data"
  mock_outputs = {
    table_arn           = "arn:aws:dynamodb:us-east-1:000000000000:table/mock"
    bucket_arns         = { artifacts = "arn:aws:s3:::mock-artifacts", audit = "arn:aws:s3:::mock-audit" }
    database_secret_arn = "arn:aws:secretsmanager:us-east-1:000000000000:secret:mock-db"
    kms_key_arn         = "arn:aws:kms:us-east-1:000000000000:key/mock"
  }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
dependency "llm" {
  config_path = "../llm"
  mock_outputs = {
    guardrail_arn        = "arn:aws:bedrock:us-east-1:000000000000:guardrail/mock"
    invoke_resource_arns = ["arn:aws:bedrock:us-east-1::foundation-model/mock"]
  }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
dependency "authorization" {
  config_path                             = "../authorization"
  mock_outputs                            = { policy_store_arn = "arn:aws:verifiedpermissions::000000000000:policy-store/mock" }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
dependency "identity" {
  config_path                             = "../identity"
  mock_outputs                            = { user_pool_arn = "arn:aws:cognito-idp:us-east-1:000000000000:userpool/mock" }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
dependency "secrets" {
  config_path = "../secrets"
  mock_outputs = {
    git_secret_arn    = "arn:aws:secretsmanager:us-east-1:000000000000:secret:mock-git"
    argocd_secret_arn = "arn:aws:secretsmanager:us-east-1:000000000000:secret:mock-argocd"
  }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}

locals {
  account = read_terragrunt_config(find_in_parent_folders("account.hcl")).locals
  region  = read_terragrunt_config(find_in_parent_folders("region.hcl")).locals
  env     = local.account.env
  ssm     = "arn:aws:ssm:${local.region.name}:${local.account.account_id}:parameter/factory/${local.env}/*"
  # Credentials of the integrations people connect. Outside factory/<env>/ on purpose, so
  # External Secrets cannot read them and they never become Kubernetes Secrets.
  integration_secrets = "arn:aws:secretsmanager:${local.region.name}:${local.account.account_id}:secret:factory-integrations/${local.env}/*"
}

inputs = {
  cluster_name = dependency.eks.outputs.cluster_name

  workloads = merge(
    # --- Agents: own queue, task-token callbacks, state, artifacts, models. Nothing else. ---
    { for role, sa in {
      intake       = "intake"
      spec         = "spec"
      coding       = "coding-ctl"
      verification = "verification"
      release      = "release"
      ops          = "ops-triage"
      } : sa => {
      namespace       = "factory-agents"
      service_account = sa
      statements = concat([
        { actions = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:ChangeMessageVisibility", "sqs:GetQueueAttributes", "sqs:GetQueueUrl"],
        resources = concat([dependency.messaging.outputs.queue_arns["agent-tasks-${role}"]], role == "ops" ? [dependency.messaging.outputs.queue_arns["ops-findings"]] : []) },
        # Task-token APIs have no resource type to scope to; the token itself is the capability.
        { actions = ["states:SendTaskSuccess", "states:SendTaskFailure", "states:SendTaskHeartbeat"], resources = ["*"] },
        { actions = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:Query", "dynamodb:TransactWriteItems"],
        resources = [dependency.data.outputs.table_arn, "${dependency.data.outputs.table_arn}/index/*"] },
        { actions = ["s3:GetObject", "s3:PutObject"], resources = ["${dependency.data.outputs.bucket_arns.artifacts}/usecases/*"] },
        { actions = ["s3:PutObject"], resources = ["${dependency.data.outputs.bucket_arns.audit}/${sa}/*"] },
        { actions = ["kms:Decrypt", "kms:GenerateDataKey"], resources = [dependency.data.outputs.kms_key_arn] },
        { actions = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"], resources = dependency.llm.outputs.invoke_resource_arns },
        { actions = ["bedrock:ApplyGuardrail"], resources = [dependency.llm.outputs.guardrail_arn] },
        { actions = ["events:PutEvents"], resources = [dependency.messaging.outputs.event_bus_arn] },
        { actions = ["ssm:GetParameter", "ssm:GetParametersByPath"], resources = [local.ssm] },
        ],
        # Only agents that touch Git get the Git identity; only the release agent reads Argo CD.
        contains(["intake", "spec", "coding", "verification", "release"], role) ? [
          { actions = ["secretsmanager:GetSecretValue"], resources = [dependency.secrets.outputs.git_secret_arn] },
        ] : [],
        role == "release" ? [
          { actions = ["secretsmanager:GetSecretValue"], resources = [dependency.secrets.outputs.argocd_secret_arn] },
        ] : [],
        role == "ops" ? [
          { actions = ["guardduty:ListDetectors", "guardduty:ListFindings", "guardduty:GetFindings", "inspector2:ListFindings", "securityhub:GetFindings", "cloudwatch:DescribeAlarms", "logs:StartQuery", "logs:GetQueryResults"], resources = ["*"] },
        ] : [],
      )
    } },

    # --- Control-plane services ---
    {
      api = {
        namespace       = "factory-system"
        service_account = "api"
        statements = [
          { actions = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:Query", "dynamodb:TransactWriteItems"],
          resources = [dependency.data.outputs.table_arn, "${dependency.data.outputs.table_arn}/index/*"] },
          { actions = ["s3:GetObject"], resources = ["${dependency.data.outputs.bucket_arns.artifacts}/usecases/*"] },
          { actions = ["kms:Decrypt", "kms:GenerateDataKey"], resources = [dependency.data.outputs.kms_key_arn] },
          { actions = ["events:PutEvents"], resources = [dependency.messaging.outputs.event_bus_arn] },
          { actions = ["states:DescribeExecution", "states:GetExecutionHistory"], resources = ["*"] },
          # Human decisions and feedback given in the GUI answer the waiting gate directly.
          { actions = ["states:SendTaskSuccess", "states:SendTaskFailure"], resources = ["*"] },
          { actions = ["verifiedpermissions:IsAuthorized", "verifiedpermissions:ListPolicies", "verifiedpermissions:GetPolicy", "verifiedpermissions:CreatePolicy", "verifiedpermissions:UpdatePolicy", "verifiedpermissions:DeletePolicy"],
          resources = [dependency.authorization.outputs.policy_store_arn] },
          { actions = ["cognito-idp:AdminInitiateAuth", "cognito-idp:GetUser", "cognito-idp:AdminListGroupsForUser"], resources = [dependency.identity.outputs.user_pool_arn] },
          { actions = ["sqs:GetQueueAttributes"], resources = values(dependency.messaging.outputs.queue_arns) },
          # Write-only: the API stores integration credentials and cannot read them back.
          { actions = ["secretsmanager:CreateSecret", "secretsmanager:PutSecretValue", "secretsmanager:DeleteSecret"], resources = [local.integration_secrets] },
          { actions = ["ssm:GetParameter", "ssm:GetParametersByPath"], resources = [local.ssm] },
        ]
      }
      # Runs the workflows configured over integrations: the only workload that reads their
      # credentials and calls the systems they point at. It cannot start work or answer gates.
      integrations = {
        namespace       = "factory-system"
        service_account = "integrations"
        statements = [
          { actions = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:ChangeMessageVisibility", "sqs:GetQueueAttributes", "sqs:GetQueueUrl"],
          resources = [dependency.messaging.outputs.queue_arns["integration-events"]] },
          { actions = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:Query"],
          resources = [dependency.data.outputs.table_arn] },
          { actions = ["kms:Decrypt", "kms:GenerateDataKey"], resources = [dependency.data.outputs.kms_key_arn] },
          { actions = ["secretsmanager:GetSecretValue"], resources = [local.integration_secrets] },
          # The "AWS" integration publishes to topics in this account named for the factory.
          { actions = ["sns:Publish"], resources = ["arn:aws:sns:${local.region.name}:${local.account.account_id}:factory-${local.env}-*"] },
          { actions = ["ssm:GetParameter", "ssm:GetParametersByPath"], resources = [local.ssm] },
        ]
      }
      approval = {
        namespace       = "factory-system"
        service_account = "approval"
        statements = [
          { actions = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:ChangeMessageVisibility", "sqs:GetQueueAttributes", "sqs:GetQueueUrl"],
          resources = [dependency.messaging.outputs.queue_arns["approval-requests"]] },
          { actions = ["states:SendTaskSuccess", "states:SendTaskFailure", "states:StopExecution"], resources = ["*"] },
          { actions = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:Query", "dynamodb:TransactWriteItems"],
          resources = [dependency.data.outputs.table_arn, "${dependency.data.outputs.table_arn}/index/*"] },
          { actions = ["kms:Decrypt", "kms:GenerateDataKey"], resources = [dependency.data.outputs.kms_key_arn] },
          { actions = ["verifiedpermissions:IsAuthorized"], resources = [dependency.authorization.outputs.policy_store_arn] },
          { actions = ["events:PutEvents"], resources = [dependency.messaging.outputs.event_bus_arn] },
          { actions = ["ssm:GetParameter", "ssm:GetParametersByPath"], resources = [local.ssm] },
        ]
      }
      workflow-starter = {
        namespace       = "factory-system"
        service_account = "workflow-starter"
        statements = [
          { actions = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:ChangeMessageVisibility", "sqs:GetQueueAttributes", "sqs:GetQueueUrl"],
          resources = [dependency.messaging.outputs.queue_arns["usecase-intake"]] },
          { actions = ["states:StartExecution"], resources = [dependency.messaging.outputs.state_machine_arn] },
          { actions = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:Query", "dynamodb:TransactWriteItems"],
          resources = [dependency.data.outputs.table_arn, "${dependency.data.outputs.table_arn}/index/*"] },
          { actions = ["kms:Decrypt", "kms:GenerateDataKey"], resources = [dependency.data.outputs.kms_key_arn] },
          { actions = ["ssm:GetParameter", "ssm:GetParametersByPath"], resources = [local.ssm] },
        ]
      }
      channel-adapters = {
        namespace       = "factory-system"
        service_account = "channel-adapters"
        statements = [
          # Publish-only: channel adapters face the internet and hold no read access to factory state.
          { actions = ["events:PutEvents"], resources = [dependency.messaging.outputs.event_bus_arn] },
          { actions = ["bedrock:ApplyGuardrail"], resources = [dependency.llm.outputs.guardrail_arn] },
          { actions = ["ssm:GetParameter", "ssm:GetParametersByPath"], resources = [local.ssm] },
        ]
      }

      # Sandboxes run model output and repository code: model access and nothing else.
      sandbox = {
        namespace       = "sandboxes"
        service_account = "sandbox"
        statements = [
          { actions = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"], resources = dependency.llm.outputs.invoke_resource_arns },
        ]
      }

      # --- Cluster operators installed by Argo CD ---
      external-secrets = {
        namespace       = "external-secrets"
        service_account = "external-secrets"
        statements = [
          { actions = ["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"],
          resources = ["arn:aws:secretsmanager:${local.region.name}:${local.account.account_id}:secret:factory/${local.env}/*"] },
          { actions = ["ssm:GetParameter", "ssm:GetParametersByPath", "ssm:DescribeParameters"], resources = [local.ssm] },
          { actions = ["kms:Decrypt"], resources = [dependency.data.outputs.kms_key_arn] },
        ]
      }
      keda = {
        namespace       = "keda"
        service_account = "keda-operator"
        statements = [
          { actions = ["sqs:GetQueueAttributes", "sqs:GetQueueUrl"], resources = values(dependency.messaging.outputs.queue_arns) },
        ]
      }
    },
  )
}
