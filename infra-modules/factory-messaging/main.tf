# Queue topology, event bus and the per-use-case workflow. Per the Terragrunt/Argo boundary,
# these definitions live here and never in application code; workloads read the resulting
# names from SSM Parameter Store.
variable "environment" { type = string }
variable "agent_roles" {
  type    = list(string)
  default = ["intake", "spec", "coding", "verification", "release", "ops"]
}
variable "archive_retention_days" {
  type    = number
  default = 30
}
variable "max_receive_count" {
  type    = number
  default = 5
}
variable "agent_heartbeat_seconds" {
  type    = number
  default = 300
}
variable "agent_timeout_seconds" {
  type    = number
  default = 7200
}
variable "review_window_seconds" {
  description = "How long one attempt of the tech review watches for the merge; below agent_timeout_seconds."
  type        = number
  default     = 6000
}
variable "gate_timeout_seconds" {
  description = "How long a human gate may stay open before the workflow fails the use case."
  type        = number
  default     = 604800
}

locals {
  prefix = "factory-${var.environment}"
  queue_names = merge(
    { for r in var.agent_roles : "agent-tasks-${r}" => "${local.prefix}-agent-tasks-${r}" },
    {
      "usecase-intake"     = "${local.prefix}-usecase-intake"
      "approval-requests"  = "${local.prefix}-approval-requests"
      "ops-findings"       = "${local.prefix}-ops-findings"
      "integration-events" = "${local.prefix}-integration-events"
    },
  )
}

resource "aws_sqs_queue" "dlq" {
  for_each                  = local.queue_names
  name                      = "${each.value}-dlq"
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "this" {
  for_each                   = local.queue_names
  name                       = each.value
  visibility_timeout_seconds = 120
  message_retention_seconds  = 345600
  receive_wait_time_seconds  = 20
  sqs_managed_sse_enabled    = true
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq[each.key].arn
    maxReceiveCount     = var.max_receive_count
  })
}

resource "aws_cloudwatch_event_bus" "this" {
  name = local.prefix
}

resource "aws_cloudwatch_event_archive" "this" {
  name             = "${local.prefix}-archive"
  event_source_arn = aws_cloudwatch_event_bus.this.arn
  retention_days   = var.archive_retention_days
}

# New work and ops/security findings enter through the same door: the intake queue. The
# workflow's own end-of-life events travel the same way so one consumer owns the use case record.
resource "aws_cloudwatch_event_rule" "intake" {
  name           = "${local.prefix}-intake"
  event_bus_name = aws_cloudwatch_event_bus.this.name
  event_pattern = jsonencode({
    "detail-type" = ["usecase.requested", "finding.detected", "usecase.monitoring", "usecase.rejected", "usecase.failed"]
  })
}

resource "aws_cloudwatch_event_target" "intake" {
  rule           = aws_cloudwatch_event_rule.intake.name
  event_bus_name = aws_cloudwatch_event_bus.this.name
  arn            = aws_sqs_queue.this["usecase-intake"].arn
}

# Alerts relayed by the channel adapters (Alertmanager) reach the ops/triage agent.
resource "aws_cloudwatch_event_rule" "alerts" {
  name           = "${local.prefix}-alerts"
  event_bus_name = aws_cloudwatch_event_bus.this.name
  event_pattern  = jsonencode({ "detail-type" = ["alert.fired"] })
}

resource "aws_cloudwatch_event_target" "alerts" {
  rule           = aws_cloudwatch_event_rule.alerts.name
  event_bus_name = aws_cloudwatch_event_bus.this.name
  arn            = aws_sqs_queue.this["ops-findings"].arn
}

# What happens to a request is copied to the worker that runs the workflows people configured
# over their integrations (post to a channel, open an issue). The worker decides which of these
# has a workflow; the rule only keeps unrelated traffic off its queue. Messages and call
# transcripts the channel adapters only monitor go nowhere else.
resource "aws_cloudwatch_event_rule" "integrations" {
  name           = "${local.prefix}-integrations"
  event_bus_name = aws_cloudwatch_event_bus.this.name
  event_pattern = jsonencode({
    "detail-type" = [
      "usecase.requested", "usecase.monitoring", "usecase.rejected", "usecase.failed",
      "approval.requested", "approval.notified", "approval.approved", "approval.rejected", "approval.rework",
      "stage.started", "stage.succeeded", "stage.failed", "stage.needs_human",
      "finding.detected",
      "message.received", "recording.received",
      "integration.test_requested", "workflow.test_requested",
    ]
  })
}

resource "aws_cloudwatch_event_target" "integrations" {
  rule           = aws_cloudwatch_event_rule.integrations.name
  event_bus_name = aws_cloudwatch_event_bus.this.name
  arn            = aws_sqs_queue.this["integration-events"].arn
}

# AWS-native findings and alarms land on the default bus; the ops/triage agent consumes them.
resource "aws_cloudwatch_event_rule" "native_findings" {
  name = "${local.prefix}-native-findings"
  event_pattern = jsonencode({
    source = ["aws.guardduty", "aws.inspector2", "aws.securityhub", "aws.cloudwatch", "aws.config"]
  })
}

resource "aws_cloudwatch_event_target" "native_findings" {
  rule = aws_cloudwatch_event_rule.native_findings.name
  arn  = aws_sqs_queue.this["ops-findings"].arn
}

data "aws_iam_policy_document" "events_to_sqs" {
  for_each = toset(["usecase-intake", "ops-findings", "integration-events"])
  statement {
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.this[each.key].arn]
    principals {
      type        = "Service"
      identifiers = ["events.amazonaws.com"]
    }
  }
}

resource "aws_sqs_queue_policy" "events_to_sqs" {
  for_each  = data.aws_iam_policy_document.events_to_sqs
  queue_url = aws_sqs_queue.this[each.key].id
  policy    = each.value.json
}

data "aws_iam_policy_document" "sfn_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["states.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "sfn" {
  name               = "${local.prefix}-workflow"
  assume_role_policy = data.aws_iam_policy_document.sfn_assume.json
}

resource "aws_iam_role_policy" "sfn" {
  name = "workflow"
  role = aws_iam_role.sfn.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["sqs:SendMessage"]
        Resource = concat([for r in var.agent_roles : aws_sqs_queue.this["agent-tasks-${r}"].arn], [aws_sqs_queue.this["approval-requests"].arn])
      },
      { Effect = "Allow", Action = ["events:PutEvents"], Resource = [aws_cloudwatch_event_bus.this.arn] },
    ]
  })
}

resource "aws_sfn_state_machine" "usecase" {
  name       = "${local.prefix}-usecase"
  role_arn   = aws_iam_role.sfn.arn
  definition = jsonencode(local.definition)
}

resource "aws_ssm_parameter" "config" {
  name = "/factory/${var.environment}/messaging"
  type = "String"
  value = jsonencode({
    eventBusName    = aws_cloudwatch_event_bus.this.name
    stateMachineArn = aws_sfn_state_machine.usecase.arn
    queues          = { for k, q in aws_sqs_queue.this : k => q.url }
    deadLetters     = { for k, q in aws_sqs_queue.dlq : k => q.url }
  })
}

output "event_bus_name" { value = aws_cloudwatch_event_bus.this.name }
output "event_bus_arn" { value = aws_cloudwatch_event_bus.this.arn }
output "state_machine_arn" { value = aws_sfn_state_machine.usecase.arn }
output "queue_urls" { value = { for k, q in aws_sqs_queue.this : k => q.url } }
output "queue_arns" { value = { for k, q in aws_sqs_queue.this : k => q.arn } }
output "dlq_arns" { value = { for k, q in aws_sqs_queue.dlq : k => q.arn } }
output "config_parameter" { value = aws_ssm_parameter.config.name }
