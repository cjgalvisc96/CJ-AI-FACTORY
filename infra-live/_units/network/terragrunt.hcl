include "root" {
  path = find_in_parent_folders("root.hcl")
}

locals {
  account = read_terragrunt_config(find_in_parent_folders("account.hcl")).locals
}
terraform {
  source = "${get_repo_root()}/infra-modules//network"
}
inputs = {
  name               = local.account.name
  vpc_cidr           = local.account.vpc_cidr
  single_nat_gateway = try(values.single_nat_gateway, true)
}
