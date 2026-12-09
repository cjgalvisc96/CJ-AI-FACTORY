variable "environment" { type = string }
variable "dlq_arns" {
  description = "Dead-letter queues to alarm on, keyed by logical name."
  type        = map(string)
  default     = {}
}
variable "log_retention_days" {
  description = "Log ingestion and storage is a steady cost driver; keep non-prod short."
  type        = number
  default     = 14
}
variable "enable_managed_prometheus" {
  description = "Create the Amazon Managed Prometheus workspace. Off where the service is unavailable; clusters then keep metrics in their in-cluster Prometheus."
  type        = bool
  default     = true
}
variable "monthly_budget_usd" {
  type    = number
  default = 500
}

locals {
  prefix = "factory-${var.environment}"
}

resource "aws_prometheus_workspace" "this" {
  count = var.enable_managed_prometheus ? 1 : 0
  alias = local.prefix
}

resource "aws_cloudwatch_log_group" "this" {
  for_each          = toset(["services", "agents", "sandboxes", "audit"])
  name              = "/factory/${var.environment}/${each.key}"
  retention_in_days = each.key == "audit" ? 365 : var.log_retention_days
}

resource "aws_sns_topic" "alerts" {
  name              = "${local.prefix}-alerts"
  kms_master_key_id = "alias/aws/sns"
}

# Anything in a DLQ is work the factory dropped: page on the first message.
resource "aws_cloudwatch_metric_alarm" "dlq" {
  for_each            = var.dlq_arns
  alarm_name          = "${local.prefix}-dlq-${each.key}"
  alarm_description   = "Messages in dead-letter queue ${each.key}"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = element(split(":", each.value), 5) }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

resource "aws_budgets_budget" "monthly" {
  name         = "${local.prefix}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  cost_filter {
    name   = "TagKeyValue"
    values = ["user:env$${var.environment}"]
  }
  notification {
    comparison_operator       = "GREATER_THAN"
    threshold                 = 80
    threshold_type            = "PERCENTAGE"
    notification_type         = "FORECASTED"
    subscriber_sns_topic_arns = [aws_sns_topic.alerts.arn]
  }
}

resource "aws_ssm_parameter" "config" {
  name = "/factory/${var.environment}/observability"
  type = "String"
  value = jsonencode({
    prometheusWorkspaceId = one(aws_prometheus_workspace.this[*].id)
    alertsTopicArn        = aws_sns_topic.alerts.arn
    logGroups             = { for k, g in aws_cloudwatch_log_group.this : k => g.name }
  })
}

output "prometheus_workspace_id" { value = one(aws_prometheus_workspace.this[*].id) }
output "alerts_topic_arn" { value = aws_sns_topic.alerts.arn }
output "log_group_arns" { value = { for k, g in aws_cloudwatch_log_group.this : k => g.arn } }
