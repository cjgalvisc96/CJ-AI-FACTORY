# Credentials the factory's workloads need for systems outside their own account: the Git
# host (the only write path to the clusters), the ticket tracker and a read-only Argo CD API token for the
# release agent. They are stored in this account's Secrets Manager and reach pods through
# External Secrets; nothing here is ever written to Git.
terraform {
  required_version = ">= 1.8"
  required_providers {
    aws    = { source = "hashicorp/aws", version = "~> 6.0" }
    random = { source = "hashicorp/random", version = "~> 3.6" }
  }
}

variable "environment" { type = string }
variable "git" {
  type      = object({ url = string, org = string, username = string, password = string })
  sensitive = true
}
variable "tickets" {
  type      = object({ url = string, token = string })
  sensitive = true
}
variable "argocd_url" { type = string }
variable "argocd_admin_password" {
  type      = string
  sensitive = true
}
variable "argocd_account" {
  type    = string
  default = "release-agent"
}

resource "aws_secretsmanager_secret" "git" {
  name                    = "factory/${var.environment}/git"
  description             = "Git identity of the factory agents"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "git" {
  secret_id     = aws_secretsmanager_secret.git.id
  secret_string = jsonencode(var.git)
}

resource "aws_secretsmanager_secret" "tickets" {
  name                    = "factory/${var.environment}/tickets"
  description             = "Ticket tracker address and API token of the factory"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "tickets" {
  secret_id     = aws_secretsmanager_secret.tickets.id
  secret_string = jsonencode(var.tickets)
}

resource "aws_secretsmanager_secret" "argocd" {
  name                    = "factory/${var.environment}/argocd"
  description             = "Read-only Argo CD API token for the release agent"
  recovery_window_in_days = 0
}

# Argo CD only mints API tokens through its own API, so this is the one provisioner in the
# codebase: it exchanges the admin password for a read-only account token and stores it.
resource "terraform_data" "argocd_token" {
  triggers_replace = [aws_secretsmanager_secret.argocd.arn, var.argocd_url, var.argocd_account]

  provisioner "local-exec" {
    interpreter = ["bash", "-c"]
    environment = {
      ARGOCD_URL      = var.argocd_url
      ARGOCD_PASSWORD = var.argocd_admin_password
      ARGOCD_ACCOUNT  = var.argocd_account
      SECRET_ID       = aws_secretsmanager_secret.argocd.id
    }
    command = <<-EOT
      set -euo pipefail
      session=$(curl -sf "$ARGOCD_URL/api/v1/session" -H 'Content-Type: application/json' \
        -d "$(jq -n --arg p "$ARGOCD_PASSWORD" '{username:"admin",password:$p}')" | jq -r .token)
      token=$(curl -sf "$ARGOCD_URL/api/v1/account/$ARGOCD_ACCOUNT/token" -H "Authorization: Bearer $session" \
        -H 'Content-Type: application/json' -d '{"name":"terragrunt"}' | jq -r .token)
      aws secretsmanager put-secret-value --secret-id "$SECRET_ID" \
        --secret-string "$(jq -n --arg u "$ARGOCD_URL" --arg t "$token" '{url:$u,token:$t}')" >/dev/null
    EOT
  }
}

# Shared secret the channel adapters require from chat/mail/alert webhooks.
resource "random_password" "channels" {
  length  = 40
  special = false
}

resource "aws_secretsmanager_secret" "channels" {
  name                    = "factory/${var.environment}/channels"
  description             = "Shared secret for inbound channel webhooks"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "channels" {
  secret_id     = aws_secretsmanager_secret.channels.id
  secret_string = jsonencode({ sharedSecret = random_password.channels.result })
}

resource "random_password" "grafana" {
  length  = 24
  special = false
}

resource "aws_secretsmanager_secret" "grafana" {
  name                    = "factory/${var.environment}/grafana"
  description             = "Grafana administrator"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "grafana" {
  secret_id     = aws_secretsmanager_secret.grafana.id
  secret_string = jsonencode({ username = "admin", password = random_password.grafana.result })
}

output "git_secret_arn" { value = aws_secretsmanager_secret.git.arn }
output "tickets_secret_arn" { value = aws_secretsmanager_secret.tickets.arn }
output "argocd_secret_arn" { value = aws_secretsmanager_secret.argocd.arn }
