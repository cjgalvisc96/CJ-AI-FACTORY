include "root" {
  path = find_in_parent_folders("root.hcl")
}
locals {
  org = read_terragrunt_config(find_in_parent_folders("org.hcl")).locals
}
terraform {
  source = "${get_repo_root()}/infra-modules//ecr"
}
inputs = {
  repositories     = ["factory/platform", "factory/gui", "factory/runner", "factory/base-python", "demo/demo-app"]
  pull_account_ids = [for name in ["factory-dev", "factory-prod", "app-nonprod", "app-prod"] : local.org.accounts[name]]
}
