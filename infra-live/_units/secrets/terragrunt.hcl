include "root" {
  path = find_in_parent_folders("root.hcl")
}

terraform {
  source = "${get_repo_root()}/infra-modules//factory-secrets"
}
locals {
  org = read_terragrunt_config(find_in_parent_folders("org.hcl")).locals
  hub = "${get_repo_root()}/infra-live/shared-tooling/us-east-1"
}
dependency "gitea" {
  config_path                             = "${local.hub}/gitea"
  mock_outputs                            = { url = "http://gitea.mock" }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
dependency "gitea_config" {
  config_path                             = "${local.hub}/gitea-config"
  mock_outputs                            = { bot_username = "mock", bot_password = "mock" }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
dependency "kanboard" {
  config_path                             = "${local.hub}/kanboard"
  mock_outputs                            = { url = "http://tickets.mock", api_token = "mock" }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
dependency "argocd" {
  config_path                             = "${local.hub}/argocd"
  mock_outputs                            = { url = "http://argocd.mock", admin_password = "mock" }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
inputs = {
  git = {
    url      = dependency.gitea.outputs.url
    org      = local.org.gitea_org
    username = dependency.gitea_config.outputs.bot_username
    password = dependency.gitea_config.outputs.bot_password
  }
  tickets = {
    url   = dependency.kanboard.outputs.url
    token = dependency.kanboard.outputs.api_token
  }
  argocd_url            = dependency.argocd.outputs.url
  argocd_admin_password = dependency.argocd.outputs.admin_password
}
