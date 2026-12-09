# Authorization lives here, as Cedar, not in application code:
#   - the autonomy matrix (which stage x environment may proceed without a human), and
#   - who may answer a gate.
# The approval service asks three questions per gate, most permissive first:
#   run? -> otherwise DISABLED;  auto? -> AUTO;  notify? -> NOTIFY;  otherwise APPROVAL.
variable "environment" { type = string }
variable "auto_stages" {
  description = "Factory stages that proceed without a human."
  type        = list(string)
}
variable "notify_stages" {
  description = "Factory stages that proceed and notify."
  type        = list(string)
}
variable "auto_release_environments" {
  type = list(string)
}
variable "notify_release_environments" {
  type = list(string)
}

locals {
  vars = {
    auto_stages                 = jsonencode(var.auto_stages)
    notify_stages               = jsonencode(var.notify_stages)
    auto_release_environments   = jsonencode(var.auto_release_environments)
    notify_release_environments = jsonencode(var.notify_release_environments)
  }
  policies = { for f in fileset("${path.module}/policies", "*.cedar") : trimsuffix(f, ".cedar") => templatefile("${path.module}/policies/${f}", local.vars) }
}

resource "aws_verifiedpermissions_policy_store" "this" {
  description = "factory-${var.environment} autonomy matrix and gate approvers"
  validation_settings {
    mode = "OFF"
  }
}

resource "aws_verifiedpermissions_policy" "this" {
  for_each        = local.policies
  policy_store_id = aws_verifiedpermissions_policy_store.this.id
  definition {
    static {
      description = each.key
      statement   = each.value
    }
  }
}

resource "aws_ssm_parameter" "config" {
  name  = "/factory/${var.environment}/authorization"
  type  = "String"
  value = jsonencode({ policyStoreId = aws_verifiedpermissions_policy_store.this.id })
}

output "policy_store_id" { value = aws_verifiedpermissions_policy_store.this.id }
output "policy_store_arn" { value = aws_verifiedpermissions_policy_store.this.arn }
output "policy_ids" { value = { for k, p in aws_verifiedpermissions_policy.this : k => p.policy_id } }
