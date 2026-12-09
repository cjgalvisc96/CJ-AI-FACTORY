include "root" {
  path = find_in_parent_folders("root.hcl")
}
include "hub" {
  path = "${get_repo_root()}/infra-live/_envcommon/hub-k8s.hcl"
}
locals {
  org = read_terragrunt_config(find_in_parent_folders("org.hcl")).locals
}
terraform {
  source = "${get_repo_root()}/infra-modules//argocd"
}
dependency "gitea" {
  config_path                             = "../gitea"
  mock_outputs                            = { url = "http://gitea.mock" }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
dependency "gitea_config" {
  config_path                             = "../gitea-config"
  mock_outputs                            = { bot_username = "mock", bot_password = "mock" }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
inputs = {
  git_url      = dependency.gitea.outputs.url
  git_org      = local.org.gitea_org
  git_username = dependency.gitea_config.outputs.bot_username
  git_password = dependency.gitea_config.outputs.bot_password
}
