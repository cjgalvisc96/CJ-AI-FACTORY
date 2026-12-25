# Gitea is the factory's Git host and CI system (the plan's GitHub/Actions slot; tickets live
# in the tracker, see ../kanboard). It has to exist before Argo CD has anything to sync, so it is a Terragrunt-owned
# bootstrap add-on on the hub rather than an Argo application.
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
variable "chart_version" {
  type    = string
  default = "12.7.0"
}
variable "runner_chart_version" {
  type    = string
  default = "0.1.4"
}
variable "admin_username" {
  type    = string
  default = "factory-admin"
}
variable "sso_issuer" { type = string }
variable "sso_client_id" { type = string }
variable "sso_client_secret" {
  type      = string
  sensitive = true
}
variable "sso_admin_group" {
  type    = string
  default = "admins"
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
  host = "gitea.${var.base_domain}"
  url  = "http://${local.host}"
}

resource "random_password" "admin" {
  length  = 24
  special = false
}

resource "random_password" "runner_token" {
  length  = 40
  special = false
}

resource "aws_secretsmanager_secret" "admin" {
  name                    = "shared/gitea/admin"
  description             = "Gitea administrator credentials"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "admin" {
  secret_id = aws_secretsmanager_secret.admin.id
  secret_string = jsonencode({
    username = var.admin_username
    password = random_password.admin.result
    url      = local.url
  })
}

resource "helm_release" "gitea" {
  name             = "gitea"
  namespace        = "gitea"
  create_namespace = true
  repository       = "https://dl.gitea.com/charts"
  chart            = "gitea"
  version          = var.chart_version
  timeout          = 600

  values = [yamlencode({
    replicaCount = 1
    strategy     = { type = "Recreate" }
    service      = { http = { type = "NodePort", port = 3000, clusterIP = "" } }
    ingress = {
      enabled   = true
      className = "alb"
      hosts     = [{ host = local.host, paths = [{ path = "/", pathType = "Prefix" }] }]
    }
    persistence = { enabled = true, size = "5Gi" }
    gitea = {
      admin = {
        username     = var.admin_username
        password     = random_password.admin.result
        email        = "factory-admin@${var.base_domain}"
        passwordMode = "keepUpdated"
      }
      config = {
        server   = { DOMAIN = local.host, ROOT_URL = "${local.url}/", SSH_DOMAIN = local.host }
        database = { DB_TYPE = "sqlite3" }
        # People only come in through the single sign-on; the local administrator and the bot
        # are the two accounts with a password here.
        service       = { DISABLE_REGISTRATION = false, ALLOW_ONLY_EXTERNAL_REGISTRATION = true }
        oauth2_client = { ENABLE_AUTO_REGISTRATION = true, USERNAME = "email", ACCOUNT_LINKING = "auto", UPDATE_AVATAR = false }
        webhook       = { ALLOWED_HOST_LIST = "*" }
        actions       = { ENABLED = true }
        repository    = { DEFAULT_BRANCH = "main", ENABLE_PUSH_CREATE_ORG = true }
        session       = { PROVIDER = "db" }
        cache         = { ADAPTER = "memory" }
        queue         = { TYPE = "level" }
      }
      oauth = [{
        name            = "keycloak"
        provider        = "openidConnect"
        key             = var.sso_client_id
        secret          = var.sso_client_secret
        autoDiscoverUrl = "${var.sso_issuer}/.well-known/openid-configuration"
        scopes          = "openid email profile groups"
        groupClaimName  = "groups"
        adminGroup      = var.sso_admin_group
      }]
      additionalConfigFromEnvs = [
        { name = "GITEA_RUNNER_REGISTRATION_TOKEN", value = random_password.runner_token.result },
      ]
    }
    "postgresql-ha"  = { enabled = false }
    postgresql       = { enabled = false }
    "valkey-cluster" = { enabled = false }
    valkey           = { enabled = false }
  })]
}

output "url" { value = local.url }
output "host" { value = local.host }
output "admin_username" { value = var.admin_username }
output "admin_password" {
  value     = random_password.admin.result
  sensitive = true
}
output "admin_secret_arn" { value = aws_secretsmanager_secret.admin.arn }
output "runner_registration_token" {
  value     = random_password.runner_token.result
  sensitive = true
}
