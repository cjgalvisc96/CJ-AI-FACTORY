# One IAM role per Kubernetes service account, bound with EKS Pod Identity. No shared roles:
# each workload gets exactly the statements listed for it.
variable "cluster_name" { type = string }
variable "environment" { type = string }
variable "workloads" {
  type = map(object({
    namespace       = string
    service_account = string
    statements = list(object({
      actions   = list(string)
      resources = list(string)
    }))
  }))
}

data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole", "sts:TagSession"]
    principals {
      type        = "Service"
      identifiers = ["pods.eks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "this" {
  for_each           = var.workloads
  name               = "factory-${var.environment}-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

resource "aws_iam_role_policy" "this" {
  for_each = var.workloads
  name     = "workload"
  role     = aws_iam_role.this[each.key].id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [for s in each.value.statements : { Effect = "Allow", Action = s.actions, Resource = s.resources }]
  })
}

resource "aws_eks_pod_identity_association" "this" {
  for_each        = var.workloads
  cluster_name    = var.cluster_name
  namespace       = each.value.namespace
  service_account = each.value.service_account
  role_arn        = aws_iam_role.this[each.key].arn
}

output "role_arns" { value = { for k, r in aws_iam_role.this : k => r.arn } }
