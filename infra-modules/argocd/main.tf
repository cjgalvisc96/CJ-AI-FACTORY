# Argo CD on the hub cluster.
#
# The plan's first choice is the managed "EKS Capability for Argo CD". The target here has no
# such capability, so this is the plan's documented fallback (section 2.4): self-managed
# Argo CD on the hub, installed by Terragrunt as a pre-GitOps add-on. It keeps the managed
# capability's constraints on purpose (no notifications controller, no config-management
# plugins, no Dex) so moving to the capability later changes this module and nothing else.
# People sign in through the factory's single sign-on, which Argo CD speaks to directly.
terraform {
  required_version = ">= 1.8"
  required_providers {
    aws    = { source = "hashicorp/aws", version = "~> 6.0" }
    helm   = { source = "hashicorp/helm", version = "~> 3.0" }
    random = { source = "hashicorp/random", version = "~> 3.6" }
  }
}

variable "cluster_name" { type = string }
variable "cluster_endpoint" { type = string }
variable "cluster_ca" { type = string }
variable "base_domain" { type = string }
variable "git_url" { type = string }
variable "git_org" { type = string }
variable "git_username" { type = string }
variable "git_password" {
  type      = string
  sensitive = true
}
variable "sso_issuer" { type = string }
variable "sso_client_id" { type = string }
variable "sso_client_secret" {
  type      = string
  sensitive = true
}
variable "gitops_repo" {
  type    = string
  default = "gitops-factory"
}
variable "chart_version" {
  type    = string
  default = "10.20.6"
}
variable "apps_chart_version" {
  type    = string
  default = "2.0.10"
}

provider "helm" {
  kubernetes = {
    host                   = var.cluster_endpoint
    cluster_ca_certificate = base64decode(var.cluster_ca)
    exec = {
      api_version = "client.authentication.k8s.io/v1beta1"
      command     = "aws"
      args        = ["eks", "get-token", "--cluster-name", var.cluster_name]
    }
  }
}

locals {
  namespace = "argocd"
  host      = "argocd.${var.base_domain}"
  repo_url  = "${var.git_url}/${var.git_org}/${var.gitops_repo}.git"
  # Service accounts that mint spoke-cluster tokens (argocd-k8s-auth aws).
  identity_service_accounts = ["argocd-application-controller", "argocd-server", "argocd-applicationset-controller"]
}

resource "random_password" "admin" {
  length  = 24
  special = false
}

resource "aws_secretsmanager_secret" "admin" {
  name                    = "shared/argocd/admin"
  description             = "Argo CD administrator credentials"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "admin" {
  secret_id = aws_secretsmanager_secret.admin.id
  secret_string = jsonencode({
    username = "admin"
    password = random_password.admin.result
    url      = "http://${local.host}"
  })
}

data "aws_iam_policy_document" "pod_identity_assume" {
  statement {
    actions = ["sts:AssumeRole", "sts:TagSession"]
    principals {
      type        = "Service"
      identifiers = ["pods.eks.amazonaws.com"]
    }
  }
}

# The one identity spoke clusters trust (through an EKS access entry). No static kubeconfigs.
resource "aws_iam_role" "argocd" {
  name               = "${var.cluster_name}-argocd"
  assume_role_policy = data.aws_iam_policy_document.pod_identity_assume.json
}

resource "aws_iam_role_policy" "argocd" {
  name = "describe-clusters"
  role = aws_iam_role.argocd.id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = ["eks:DescribeCluster"], Resource = "*" }]
  })
}

resource "aws_eks_pod_identity_association" "argocd" {
  for_each        = toset(local.identity_service_accounts)
  cluster_name    = var.cluster_name
  namespace       = local.namespace
  service_account = each.key
  role_arn        = aws_iam_role.argocd.arn
}

resource "helm_release" "argocd" {
  name             = "argocd"
  namespace        = local.namespace
  create_namespace = true
  repository       = "https://argoproj.github.io/argo-helm"
  chart            = "argo-cd"
  version          = var.chart_version
  timeout          = 600

  values = [yamlencode({
    global = { domain = local.host, env = [{ name = "AWS_REGION", value = "us-east-1" }] }
    configs = {
      params = {
        "server.insecure"                                   = true
        "applicationsetcontroller.enable.progressive.syncs" = true
      }
      cm = {
        "timeout.reconciliation"             = "30s"
        "application.resourceTrackingMethod" = "annotation"
        "accounts.release-agent"             = "apiKey"
        url                                  = "http://${local.host}"
        "oidc.config" = yamlencode({
          name            = "Keycloak"
          issuer          = var.sso_issuer
          clientID        = var.sso_client_id
          clientSecret    = "$oidc.keycloak.clientSecret"
          requestedScopes = ["openid", "profile", "email", "groups"]
        })
      }
      rbac = {
        # The release agent only reads application state (it never syncs or edits: Git is the write path).
        # People: factory administrators run Argo CD, everyone else who can sign in may look.
        "policy.csv"     = "p, release-agent, applications, get, */*, allow\np, release-agent, projects, get, *, allow\ng, admins, role:admin\n"
        "policy.default" = "role:readonly"
        scopes           = "[groups]"
      }
      secret = {
        argocdServerAdminPassword = bcrypt(random_password.admin.result)
        extra                     = { "oidc.keycloak.clientSecret" = var.sso_client_secret }
      }
      credentialTemplates = {
        gitea = {
          url      = "${var.git_url}/${var.git_org}"
          username = var.git_username
          password = var.git_password
        }
      }
    }
    dex           = { enabled = false }
    notifications = { enabled = false }
    server = {
      service = { type = "NodePort" }
      ingress = {
        enabled          = true
        ingressClassName = "alb"
        hostname         = local.host
        annotations      = { "alb.ingress.kubernetes.io/healthcheck-path" = "/healthz" }
      }
    }
  })]

  lifecycle {
    ignore_changes = [values] # bcrypt() salts differently on every plan
  }
  depends_on = [aws_eks_pod_identity_association.argocd]
}

resource "helm_release" "root" {
  name       = "root-${var.cluster_name}"
  namespace  = local.namespace
  repository = "https://argoproj.github.io/argo-helm"
  chart      = "argocd-apps"
  version    = var.apps_chart_version

  values = [yamlencode({
    projects = {
      platform = {
        namespace                = local.namespace
        description              = "Cluster add-ons and the factory itself"
        sourceRepos              = ["*"] # platform team: charts come from upstream registries and the Git host
        destinations             = [{ namespace = "*", name = "*" }]
        clusterResourceWhitelist = [{ group = "*", kind = "*" }]
      }
    }
    applications = {
      "root-${var.cluster_name}" = {
        namespace  = local.namespace
        project    = "platform"
        finalizers = ["resources-finalizer.argocd.argoproj.io"]
        source = {
          repoURL        = local.repo_url
          targetRevision = "main"
          path           = "clusters/${var.cluster_name}"
        }
        destination = { name = "in-cluster", namespace = local.namespace }
        syncPolicy = {
          automated   = { prune = true, selfHeal = true }
          syncOptions = ["CreateNamespace=true"]
        }
        # Argo CD adds its own finalizers to child applications whose charts have delete hooks.
        ignoreDifferences = [{ group = "argoproj.io", kind = "Application", jsonPointers = ["/metadata/finalizers"] }]
      }
    }
  })]

  depends_on = [helm_release.argocd]
}

output "namespace" { value = local.namespace }
output "url" { value = "http://${local.host}" }
output "role_arn" { value = aws_iam_role.argocd.arn }
output "gitops_repo_url" { value = local.repo_url }
output "admin_secret_arn" { value = aws_secretsmanager_secret.admin.arn }
output "admin_password" {
  value     = random_password.admin.result
  sensitive = true
}
