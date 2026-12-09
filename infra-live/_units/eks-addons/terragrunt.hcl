include "root" {
  path = find_in_parent_folders("root.hcl")
}

terraform {
  source = "${get_repo_root()}/infra-modules//eks-addons"
}
dependency "eks" {
  config_path = "../eks"
  mock_outputs = {
    cluster_name     = "mock"
    cluster_endpoint = "https://localhost:6700"
    cluster_ca       = "bW9jaw=="
  }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
dependency "network" {
  config_path                             = "../network"
  mock_outputs                            = { public_subnet_ids = ["subnet-00000004", "subnet-00000005", "subnet-00000006"] }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
inputs = {
  cluster_name      = dependency.eks.outputs.cluster_name
  cluster_endpoint  = dependency.eks.outputs.cluster_endpoint
  cluster_ca        = dependency.eks.outputs.cluster_ca
  public_subnet_ids = dependency.network.outputs.public_subnet_ids
}
