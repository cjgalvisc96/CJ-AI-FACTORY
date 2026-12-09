# Per-account baseline: the guardrails every account gets before any workload does.
variable "account_name" { type = string }
variable "account_id" { type = string }
variable "org_prefix" { type = string }
variable "ci_oidc_issuer_url" {
  description = "OIDC issuer of the CI system that runs the Terragrunt pipeline."
  type        = string
}
variable "ci_oidc_subjects" {
  description = "Token subjects (repo/branch/environment) allowed to assume each pipeline role."
  type = object({
    deployer = list(string)
    planner  = list(string)
  })
}
variable "monthly_budget_usd" {
  type    = number
  default = 200
}

resource "aws_iam_account_alias" "this" {
  account_alias = "${var.org_prefix}-${var.account_name}"
}

resource "aws_iam_account_password_policy" "this" {
  minimum_password_length        = 14
  require_lowercase_characters   = true
  require_uppercase_characters   = true
  require_numbers                = true
  require_symbols                = true
  password_reuse_prevention      = 24
  max_password_age               = 90
  allow_users_to_change_password = true
}

resource "aws_s3_account_public_access_block" "this" {
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_ebs_encryption_by_default" "this" {
  enabled = true
}

resource "aws_guardduty_detector" "this" {
  enable = true
}

# The only principals that may change infrastructure: assumed by the pipeline through OIDC,
# scoped to repo, branch and environment. No static keys, and agents never hold these.
resource "aws_iam_openid_connect_provider" "ci" {
  url            = var.ci_oidc_issuer_url
  client_id_list = ["sts.amazonaws.com"]
}

locals {
  issuer_host = replace(replace(var.ci_oidc_issuer_url, "https://", ""), "http://", "")
  pipeline_roles = {
    terragrunt-deployer = { subjects = var.ci_oidc_subjects.deployer, policy = "arn:aws:iam::aws:policy/AdministratorAccess" }
    terragrunt-planner  = { subjects = var.ci_oidc_subjects.planner, policy = "arn:aws:iam::aws:policy/ReadOnlyAccess" }
  }
}

data "aws_iam_policy_document" "ci_assume" {
  for_each = local.pipeline_roles
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.ci.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "${local.issuer_host}:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringLike"
      variable = "${local.issuer_host}:sub"
      values   = each.value.subjects
    }
  }
}

resource "aws_iam_role" "pipeline" {
  for_each             = local.pipeline_roles
  name                 = each.key
  assume_role_policy   = data.aws_iam_policy_document.ci_assume[each.key].json
  max_session_duration = 3600
}

resource "aws_iam_role_policy_attachment" "pipeline" {
  for_each   = local.pipeline_roles
  role       = aws_iam_role.pipeline[each.key].name
  policy_arn = each.value.policy
}

resource "aws_budgets_budget" "account" {
  name         = "${var.org_prefix}-${var.account_name}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"
}

output "deployer_role_arn" { value = aws_iam_role.pipeline["terragrunt-deployer"].arn }
output "planner_role_arn" { value = aws_iam_role.pipeline["terragrunt-planner"].arn }
output "guardduty_detector_id" { value = aws_guardduty_detector.this.id }
