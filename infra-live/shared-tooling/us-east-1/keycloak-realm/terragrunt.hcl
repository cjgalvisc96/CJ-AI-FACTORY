include "root" {
  path = find_in_parent_folders("root.hcl")
}
terraform {
  source = "${get_repo_root()}/infra-modules//keycloak-realm"
}
dependency "keycloak" {
  config_path = "../keycloak"
  mock_outputs = {
    url            = "http://sso.mock"
    admin_username = "mock"
    admin_password = "mock"
  }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
inputs = {
  keycloak_url   = dependency.keycloak.outputs.url
  admin_username = dependency.keycloak.outputs.admin_username
  admin_password = dependency.keycloak.outputs.admin_password
}
