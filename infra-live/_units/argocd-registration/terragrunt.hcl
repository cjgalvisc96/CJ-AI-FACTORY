include "root" {
  path = find_in_parent_folders("root.hcl")
}

locals {
  org       = read_terragrunt_config(find_in_parent_folders("org.hcl")).locals
  account   = read_terragrunt_config(find_in_parent_folders("account.hcl")).locals
  hub       = "${get_repo_root()}/infra-live/shared-tooling/us-east-1"
  hub_creds = try(jsondecode(file("${get_repo_root()}/.local/creds/shared-tooling.json")), { access_key_id = "mock", secret_access_key = "mock" })
}
terraform {
  source = "${get_repo_root()}/infra-modules//argocd-cluster"
}
dependency "eks" {
  config_path = "../eks"
  mock_outputs = {
    cluster_name     = "mock"
    cluster_arn      = "arn:aws:eks:us-east-1:000000000000:cluster/mock"
    cluster_endpoint = "https://localhost:6700"
    cluster_ca       = "bW9jaw=="
  }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
dependencies {
  paths = ["../eks-addons"]
}
dependency "hub_eks" {
  config_path = "${local.hub}/eks"
  mock_outputs = {
    cluster_name     = "hub"
    cluster_endpoint = "https://localhost:6700"
    cluster_ca       = "bW9jaw=="
  }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
dependency "argocd" {
  config_path                             = "${local.hub}/argocd"
  mock_outputs                            = { namespace = "argocd", gitops_repo_url = "http://gitea.mock/factory/gitops-factory.git" }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
inputs = {
  hub_cluster_name     = dependency.hub_eks.outputs.cluster_name
  hub_cluster_endpoint = dependency.hub_eks.outputs.cluster_endpoint
  hub_cluster_ca       = dependency.hub_eks.outputs.cluster_ca
  # On real AWS this is an assume-role into shared-tooling; the emulator uses that account's deployer key.
  hub_exec_env = {
    AWS_ACCESS_KEY_ID     = local.hub_creds.access_key_id
    AWS_SECRET_ACCESS_KEY = local.hub_creds.secret_access_key
  }
  argocd_namespace = dependency.argocd.outputs.namespace
  gitops_repo_url  = dependency.argocd.outputs.gitops_repo_url

  spoke_cluster_name     = dependency.eks.outputs.cluster_name
  spoke_cluster_arn      = dependency.eks.outputs.cluster_arn
  spoke_cluster_endpoint = dependency.eks.outputs.cluster_endpoint
  spoke_cluster_ca       = dependency.eks.outputs.cluster_ca
  labels = {
    "factory.cj/role"    = values.role
    "factory.cj/env"     = local.account.env
    "factory.cj/account" = local.account.name
  }
}
