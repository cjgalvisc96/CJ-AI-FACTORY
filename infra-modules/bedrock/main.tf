# Model access is configuration, not code: agents read model ids and the guardrail from SSM.
variable "environment" { type = string }
variable "default_model_id" {
  description = "Inference profile for reasoning-heavy agents (spec, coding, verification)."
  type        = string
  default     = "us.anthropic.claude-sonnet-4-5-20250929-v1:0"
}
variable "small_model_id" {
  description = "Cheaper model for classification-style tasks (intake dedupe, triage). Token spend is the largest variable cost."
  type        = string
  default     = "us.anthropic.claude-haiku-4-5-20251001-v1:0"
}
variable "model_prices" {
  description = "Price per million input and output tokens, by model id, in USD. Used only to show what a request cost; billing is whatever the provider charges."
  type        = map(object({ input = number, output = number }))
  default     = {}
}
variable "daily_token_budget" {
  type    = number
  default = 2000000
}
variable "use_case_token_budget" {
  type    = number
  default = 400000
}

data "aws_region" "current" {}
data "aws_caller_identity" "current" {}

resource "aws_bedrock_guardrail" "this" {
  name                      = "factory-${var.environment}"
  description               = "Applied to untrusted inbound text (channels, tickets, repo content) and to agent output"
  blocked_input_messaging   = "This request was blocked by the factory guardrail."
  blocked_outputs_messaging = "This response was blocked by the factory guardrail."

  content_policy_config {
    filters_config {
      type            = "PROMPT_ATTACK"
      input_strength  = "HIGH"
      output_strength = "NONE"
    }
    filters_config {
      type            = "MISCONDUCT"
      input_strength  = "MEDIUM"
      output_strength = "MEDIUM"
    }
  }

  sensitive_information_policy_config {
    dynamic "pii_entities_config" {
      for_each = ["EMAIL", "PHONE", "CREDIT_DEBIT_CARD_NUMBER", "AWS_SECRET_KEY", "PASSWORD"]
      content {
        type   = pii_entities_config.value
        action = contains(["AWS_SECRET_KEY", "PASSWORD", "CREDIT_DEBIT_CARD_NUMBER"], pii_entities_config.value) ? "BLOCK" : "ANONYMIZE"
      }
    }
  }
}

locals {
  model_arns = [
    for id in distinct([var.default_model_id, var.small_model_id]) :
    startswith(id, "us.") || startswith(id, "eu.") || startswith(id, "global.")
    ? "arn:aws:bedrock:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:inference-profile/${id}"
    : "arn:aws:bedrock:${data.aws_region.current.region}::foundation-model/${id}"
  ]
}

resource "aws_ssm_parameter" "config" {
  name = "/factory/${var.environment}/llm"
  type = "String"
  value = jsonencode({
    defaultModelId     = var.default_model_id
    smallModelId       = var.small_model_id
    guardrailId        = aws_bedrock_guardrail.this.guardrail_id
    guardrailVersion   = aws_bedrock_guardrail.this.version
    dailyTokenBudget   = var.daily_token_budget
    useCaseTokenBudget = var.use_case_token_budget
    prices             = var.model_prices
  })
}

output "guardrail_id" { value = aws_bedrock_guardrail.this.guardrail_id }
output "guardrail_arn" { value = aws_bedrock_guardrail.this.guardrail_arn }
output "model_arns" { value = local.model_arns }
output "invoke_resource_arns" {
  description = "What bedrock:InvokeModel is scoped to: the approved models/profiles and, for cross-region profiles, the underlying foundation models."
  value       = concat(local.model_arns, ["arn:aws:bedrock:*::foundation-model/anthropic.*"])
}
