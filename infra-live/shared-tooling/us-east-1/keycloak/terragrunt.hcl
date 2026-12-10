include "root" {
  path = find_in_parent_folders("root.hcl")
}
include "hub" {
  path = "${get_repo_root()}/infra-live/_envcommon/hub-k8s.hcl"
}
terraform {
  source = "${get_repo_root()}/infra-modules//keycloak"
}
dependency "network" {
  config_path = "../network"
  mock_outputs = {
    vpc_id             = "vpc-00000000"
    vpc_cidr           = "10.0.0.0/16"
    private_subnet_ids = ["subnet-00000001", "subnet-00000002", "subnet-00000003"]
  }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
inputs = {
  vpc_id     = dependency.network.outputs.vpc_id
  vpc_cidr   = dependency.network.outputs.vpc_cidr
  subnet_ids = dependency.network.outputs.private_subnet_ids
}
