# Organization, repositories and the service identities that write to Git.
# Git is the only write path into the clusters, so these tokens are the release boundary:
# the bot can push branches and open PRs, and protected branches still need a human or CI.
terraform {
  required_version = ">= 1.8"
  required_providers {
    aws    = { source = "hashicorp/aws", version = "~> 6.0" }
    gitea  = { source = "go-gitea/gitea", version = "~> 0.7" }
    random = { source = "hashicorp/random", version = "~> 3.6" }
  }
}

variable "gitea_url" { type = string }
variable "admin_username" { type = string }
variable "admin_password" {
  type      = string
  sensitive = true
}
variable "org" { type = string }
variable "base_domain" { type = string }
variable "repositories" {
  description = "Repository name => description."
  type        = map(string)
}

provider "gitea" {
  base_url = var.gitea_url
  username = var.admin_username
  password = var.admin_password
}

resource "gitea_org" "this" {
  name        = var.org
  description = "CJ AI Software Factory"
  visibility  = "private"
}

resource "gitea_repository" "this" {
  for_each       = var.repositories
  username       = gitea_org.this.name
  name           = each.key
  description    = each.value
  private        = true
  auto_init      = false
  default_branch = "main"
  has_issues     = true
}

resource "random_password" "bot" {
  length  = 24
  special = false
}

resource "gitea_user" "bot" {
  username             = "factory-bot"
  login_name           = "factory-bot"
  email                = "factory-bot@${var.base_domain}"
  password             = random_password.bot.result
  must_change_password = false
  visibility           = "private"
}

resource "gitea_team" "agents" {
  name                     = "agents"
  organisation             = gitea_org.this.name
  description              = "Factory agents: push branches, open pull requests, manage issues"
  permission               = "write"
  include_all_repositories = true
  units                    = "repo.code,repo.issues,repo.pulls,repo.releases,repo.actions"
}

resource "gitea_team_membership" "bot" {
  team_id  = gitea_team.agents.id
  username = gitea_user.bot.username
}

resource "aws_secretsmanager_secret" "bot" {
  name                    = "shared/gitea/factory-bot"
  description             = "Git identity used by factory agents and Argo CD"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "bot" {
  secret_id = aws_secretsmanager_secret.bot.id
  secret_string = jsonencode({
    username = gitea_user.bot.username
    password = random_password.bot.result
    url      = var.gitea_url
    org      = gitea_org.this.name
  })
}

output "org" { value = gitea_org.this.name }
output "bot_username" { value = gitea_user.bot.username }
output "bot_password" {
  value     = random_password.bot.result
  sensitive = true
}
output "bot_secret_arn" { value = aws_secretsmanager_secret.bot.arn }
output "repositories" { value = keys(var.repositories) }
