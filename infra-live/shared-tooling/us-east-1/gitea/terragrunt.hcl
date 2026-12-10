include "root" {
  path = find_in_parent_folders("root.hcl")
}
include "hub" {
  path = "${get_repo_root()}/infra-live/_envcommon/hub-k8s.hcl"
}
terraform {
  source = "${get_repo_root()}/infra-modules//gitea"
}
dependency "sso" {
  config_path = "../keycloak-realm"
  mock_outputs = {
    issuer              = "http://sso.mock/realms/factory"
    gitea_client_id     = "mock"
    gitea_client_secret = "mock"
  }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
inputs = {
  sso_issuer        = dependency.sso.outputs.issuer
  sso_client_id     = dependency.sso.outputs.gitea_client_id
  sso_client_secret = dependency.sso.outputs.gitea_client_secret
}
