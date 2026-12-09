# Management account: the organization, its OU structure and the SCPs that bound every
# member account. No workloads live here.
variable "allowed_regions" {
  type    = list(string)
  default = ["us-east-1", "us-west-2"]
}

resource "aws_organizations_organization" "this" {
  feature_set                   = "ALL"
  enabled_policy_types          = ["SERVICE_CONTROL_POLICY"]
  aws_service_access_principals = ["cloudtrail.amazonaws.com", "config.amazonaws.com", "guardduty.amazonaws.com", "sso.amazonaws.com"]
}

resource "aws_organizations_organizational_unit" "this" {
  for_each  = toset(["security", "infrastructure", "factory", "workloads"])
  name      = each.key
  parent_id = aws_organizations_organization.this.roots[0].id
}

locals {
  scps = {
    deny-leave-org = {
      description = "Member accounts cannot leave the organization"
      targets     = ["security", "infrastructure", "factory", "workloads"]
      statement   = [{ Sid = "DenyLeave", Effect = "Deny", Action = ["organizations:LeaveOrganization"], Resource = "*" }]
    }
    protect-audit-trail = {
      description = "Nobody in a member account may stop or delete audit logging or threat detection"
      targets     = ["security", "infrastructure", "factory", "workloads"]
      statement = [{
        Sid      = "ProtectAudit"
        Effect   = "Deny"
        Action   = ["cloudtrail:StopLogging", "cloudtrail:DeleteTrail", "guardduty:DeleteDetector", "config:DeleteConfigurationRecorder", "config:StopConfigurationRecorder"]
        Resource = "*"
      }]
    }
    restrict-regions = {
      description = "Workloads only run in approved regions (data residency, Bedrock region pinning)"
      targets     = ["factory", "workloads"]
      statement = [{
        Sid       = "DenyOtherRegions"
        Effect    = "Deny"
        NotAction = ["iam:*", "organizations:*", "route53:*", "cloudfront:*", "sts:*", "support:*", "budgets:*"]
        Resource  = "*"
        Condition = { StringNotEquals = { "aws:RequestedRegion" = var.allowed_regions } }
      }]
    }
    infra-only-by-pipeline = {
      description = "Only the Terragrunt pipeline roles change infrastructure in factory and workload accounts"
      targets     = ["factory", "workloads"]
      statement = [{
        Sid       = "DenyInfraOutsidePipeline"
        Effect    = "Deny"
        Action    = ["eks:CreateCluster", "eks:DeleteCluster", "ec2:CreateVpc", "ec2:DeleteVpc", "iam:CreateRole", "iam:DeleteRole", "iam:PutRolePolicy", "iam:AttachRolePolicy"]
        Resource  = "*"
        Condition = { ArnNotLike = { "aws:PrincipalArn" = ["arn:aws:iam::*:role/terragrunt-deployer", "arn:aws:iam::*:user/terragrunt-deployer"] } }
      }]
    }
  }
  attachments = merge([for name, scp in local.scps : { for t in scp.targets : "${name}/${t}" => { policy = name, ou = t } }]...)
}

resource "aws_organizations_policy" "scp" {
  for_each    = local.scps
  name        = each.key
  description = each.value.description
  type        = "SERVICE_CONTROL_POLICY"
  content     = jsonencode({ Version = "2012-10-17", Statement = each.value.statement })
  depends_on  = [aws_organizations_organization.this]
}

resource "aws_organizations_policy_attachment" "scp" {
  for_each  = local.attachments
  policy_id = aws_organizations_policy.scp[each.value.policy].id
  target_id = aws_organizations_organizational_unit.this[each.value.ou].id
}

output "organization_id" { value = aws_organizations_organization.this.id }
output "ou_ids" { value = { for k, ou in aws_organizations_organizational_unit.this : k => ou.id } }
