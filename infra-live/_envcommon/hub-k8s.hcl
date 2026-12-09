# Shared wiring for units that install something onto the hub cluster.
dependency "eks" {
  config_path = "${get_repo_root()}/infra-live/shared-tooling/us-east-1/eks"
  mock_outputs = {
    cluster_name     = "hub"
    cluster_endpoint = "https://localhost:6700"
    cluster_ca       = "bW9jaw=="
  }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
dependencies {
  paths = ["${get_repo_root()}/infra-live/shared-tooling/us-east-1/eks-addons"]
}
inputs = {
  cluster_name     = dependency.eks.outputs.cluster_name
  cluster_endpoint = dependency.eks.outputs.cluster_endpoint
  cluster_ca       = dependency.eks.outputs.cluster_ca
}
