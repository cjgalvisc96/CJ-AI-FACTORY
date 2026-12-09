include "root" {
  path = find_in_parent_folders("root.hcl")
}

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
dependency "argocd" {
  config_path                             = "${get_repo_root()}/infra-live/shared-tooling/us-east-1/argocd"
  mock_outputs                            = { role_arn = "arn:aws:iam::000000000000:role/hub-argocd" }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
inputs = {
  cluster_name = values.cluster_name
  vpc_id       = dependency.network.outputs.vpc_id
  subnet_ids   = concat(dependency.network.outputs.private_subnet_ids, dependency.network.outputs.public_subnet_ids)
  # The hub Argo CD role is the only outside identity admitted to this cluster.
  admin_principal_arns = { hub-argocd = dependency.argocd.outputs.role_arn }
}
