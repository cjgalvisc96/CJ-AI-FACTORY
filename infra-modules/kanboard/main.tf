# Kanboard is the factory's ticket tracker: one board per app, one column per ticket status.
# It fills the slot a hosted tracker would have and, like Gitea, runs on the hub so every
# factory environment shares it.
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
variable "image" {
  description = "Kanboard image, by digest (1.2.60)."
  type        = string
  default     = "kanboard/kanboard@sha256:b6f8947d588fdb71e2bd7bca22cd9f07ca8b04366265fa20b81ca41b2cd628ce"
}
variable "admin_username" {
  type    = string
  default = "factory-admin"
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
  host = "tickets.${var.base_domain}"
  url  = "http://${local.host}"
}

resource "random_password" "api_token" {
  length  = 48
  special = false
}

resource "random_password" "admin" {
  length  = 24
  special = false
}

# The administrator is created with this password by the seed step; Kanboard has no setting
# for it. The API token is what the factory's agents use.
resource "aws_secretsmanager_secret" "admin" {
  name                    = "shared/kanboard/admin"
  description             = "Kanboard administrator credentials and API token"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "admin" {
  secret_id = aws_secretsmanager_secret.admin.id
  secret_string = jsonencode({
    username = var.admin_username
    password = random_password.admin.result
    token    = random_password.api_token.result
    url      = local.url
  })
}

resource "helm_release" "kanboard" {
  name             = "kanboard"
  namespace        = "kanboard"
  create_namespace = true
  chart            = "${path.module}/chart"
  timeout          = 300

  values = [yamlencode({
    image = var.image
    host  = local.host
  })]
  set_sensitive = [{ name = "apiToken", value = random_password.api_token.result }]
}

output "url" { value = local.url }
output "api_token" {
  value     = random_password.api_token.result
  sensitive = true
}
output "admin_secret_arn" { value = aws_secretsmanager_secret.admin.arn }
