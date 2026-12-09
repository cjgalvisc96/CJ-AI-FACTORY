terraform {
  source = "${get_repo_root()}/infra-modules//eks-cluster"
}
dependency "network" {
  config_path = "../network"
  mock_outputs = {
    vpc_id             = "vpc-00000000"
    private_subnet_ids = ["subnet-00000001", "subnet-00000002", "subnet-00000003"]
    public_subnet_ids  = ["subnet-00000004", "subnet-00000005", "subnet-00000006"]
  }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
inputs = {
  vpc_id     = dependency.network.outputs.vpc_id
  subnet_ids = concat(dependency.network.outputs.private_subnet_ids, dependency.network.outputs.public_subnet_ids)
}
