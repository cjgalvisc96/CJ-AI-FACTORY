include "root" {
  path = find_in_parent_folders("root.hcl")
}
locals {
  org = read_terragrunt_config(find_in_parent_folders("org.hcl")).locals
}
terraform {
  source = "${get_repo_root()}/infra-modules//gitea-config"
}
dependency "gitea" {
  config_path = "../gitea"
  mock_outputs = {
    url            = "http://gitea.mock"
    admin_username = "mock"
    admin_password = "mock"
  }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
inputs = {
  gitea_url      = dependency.gitea.outputs.url
  admin_username = dependency.gitea.outputs.admin_username
  admin_password = dependency.gitea.outputs.admin_password
  org            = local.org.gitea_org
  repositories = {
    infra-modules  = "Versioned OpenTofu modules. No environment data."
    infra-live     = "Terragrunt units and stacks per account/region. Inputs and wiring only."
    platform       = "Factory application code, charts, workflows, evals."
    gitops-factory = "Argo CD applications for the hub, factory and app clusters."
    gitops-demo    = "Per-project manifests for the demo project, written by the release agent."
    demo-app       = "Pilot project the factory ships changes to."
  }
}
