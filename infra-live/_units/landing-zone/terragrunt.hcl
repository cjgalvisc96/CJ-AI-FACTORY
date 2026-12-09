include "root" {
  path = find_in_parent_folders("root.hcl")
}

locals {
  org     = read_terragrunt_config(find_in_parent_folders("org.hcl")).locals
  account = read_terragrunt_config(find_in_parent_folders("account.hcl")).locals
  repo    = "repo:${local.org.gitea_org}/infra-live"
}
terraform {
  source = "${get_repo_root()}/infra-modules//landing-zone"
}
inputs = {
  ci_oidc_issuer_url = "https://gitea.${local.org.base_domain}"
  ci_oidc_subjects = {
    # Apply only from main, in this account's protected environment. Plan from any pull request.
    deployer = ["${local.repo}:ref:refs/heads/main:environment:${local.account.name}"]
    planner  = ["${local.repo}:pull_request", "${local.repo}:ref:refs/heads/*"]
  }
}
