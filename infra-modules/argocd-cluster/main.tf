# Registers one spoke EKS cluster with the hub Argo CD and gives it its single root Application.
# Authentication is IAM end to end: the hub's Argo CD role mints an EKS token for the spoke
# (argocd-k8s-auth), and the spoke admits that role through an EKS access entry.
terraform {
  required_version = ">= 1.8"
  required_providers {
    kubernetes = { source = "hashicorp/kubernetes", version = "~> 3.0" }
    helm       = { source = "hashicorp/helm", version = "~> 3.0" }
  }
}

variable "hub_cluster_name" { type = string }
variable "hub_cluster_endpoint" { type = string }
variable "hub_cluster_ca" { type = string }
variable "hub_exec_env" {
  description = "Environment for the hub token helper when the caller's own credentials belong to another account."
  type        = map(string)
  default     = {}
  sensitive   = true
}
variable "argocd_namespace" { type = string }
variable "gitops_repo_url" { type = string }

variable "spoke_cluster_name" { type = string }
variable "spoke_cluster_arn" { type = string }
variable "spoke_cluster_endpoint" { type = string }
variable "spoke_cluster_ca" { type = string }
variable "labels" {
  description = "Labels ApplicationSet cluster generators select on (role, env, account)."
  type        = map(string)
  default     = {}
}
variable "apps_chart_version" {
  type    = string
  default = "2.0.10"
}

locals {
  hub_exec = {
    api_version = "client.authentication.k8s.io/v1beta1"
    command     = "aws"
    args        = ["eks", "get-token", "--cluster-name", var.hub_cluster_name]
    env         = var.hub_exec_env
  }
}

provider "kubernetes" {
  host                   = var.hub_cluster_endpoint
  cluster_ca_certificate = base64decode(var.hub_cluster_ca)
  exec {
    api_version = local.hub_exec.api_version
    command     = local.hub_exec.command
    args        = local.hub_exec.args
    env         = local.hub_exec.env
  }
}

provider "helm" {
  kubernetes = {
    host                   = var.hub_cluster_endpoint
    cluster_ca_certificate = base64decode(var.hub_cluster_ca)
    exec                   = local.hub_exec
  }
}

resource "kubernetes_secret_v1" "cluster" {
  metadata {
    name      = "cluster-${var.spoke_cluster_name}"
    namespace = var.argocd_namespace
    labels = merge(var.labels, {
      "argocd.argoproj.io/secret-type" = "cluster"
      "factory.cj/cluster"             = var.spoke_cluster_name
    })
    annotations = { "factory.cj/cluster-arn" = var.spoke_cluster_arn }
  }
  data = {
    name   = var.spoke_cluster_name
    server = var.spoke_cluster_endpoint
    config = jsonencode({
      awsAuthConfig   = { clusterName = var.spoke_cluster_name }
      tlsClientConfig = { insecure = false, caData = var.spoke_cluster_ca }
    })
  }
}

resource "helm_release" "root" {
  name       = "root-${var.spoke_cluster_name}"
  namespace  = var.argocd_namespace
  repository = "https://argoproj.github.io/argo-helm"
  chart      = "argocd-apps"
  version    = var.apps_chart_version

  values = [yamlencode({
    applications = {
      "root-${var.spoke_cluster_name}" = {
        namespace  = var.argocd_namespace
        project    = "platform"
        finalizers = ["resources-finalizer.argocd.argoproj.io"]
        source = {
          repoURL        = var.gitops_repo_url
          targetRevision = "main"
          path           = "clusters/${var.spoke_cluster_name}"
        }
        # Child Application objects live on the hub; their own destinations point at the spoke.
        destination = { name = "in-cluster", namespace = var.argocd_namespace }
        syncPolicy = {
          automated   = { prune = true, selfHeal = true }
          syncOptions = ["CreateNamespace=true"]
        }
        # Argo CD adds its own finalizers to child applications whose charts have delete hooks.
        ignoreDifferences = [{ group = "argoproj.io", kind = "Application", jsonPointers = ["/metadata/finalizers"] }]
      }
    }
  })]

  depends_on = [kubernetes_secret_v1.cluster]
}

output "cluster_secret" { value = kubernetes_secret_v1.cluster.metadata[0].name }
