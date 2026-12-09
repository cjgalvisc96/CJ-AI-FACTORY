include "root" {
  path = find_in_parent_folders("root.hcl")
}

terraform {
  source = "${get_repo_root()}/infra-modules//observability"
}
dependency "messaging" {
  config_path                             = "../messaging"
  mock_outputs                            = { dlq_arns = {} }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
locals {
  org = read_terragrunt_config(find_in_parent_folders("org.hcl")).locals
}
inputs = {
  enable_managed_prometheus = local.org.managed_prometheus
  dlq_arns                  = dependency.messaging.outputs.dlq_arns
  log_retention_days        = try(values.log_retention_days, 14)
  monthly_budget_usd        = try(values.monthly_budget_usd, 500)
}
