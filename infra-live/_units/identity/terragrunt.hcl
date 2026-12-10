include "root" {
  path = find_in_parent_folders("root.hcl")
}

locals {
  org = read_terragrunt_config(find_in_parent_folders("org.hcl")).locals
  hub = "${get_repo_root()}/infra-live/shared-tooling/us-east-1"
}
terraform {
  source = "${get_repo_root()}/infra-modules//keycloak-clients"
}
dependency "keycloak" {
  config_path = "${local.hub}/keycloak"
  mock_outputs = {
    url            = "http://sso.mock"
    admin_username = "mock"
    admin_password = "mock"
  }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
dependency "realm" {
  config_path = "${local.hub}/keycloak-realm"
  mock_outputs = {
    realm        = "factory"
    issuer       = "http://sso.mock/realms/factory"
    groups_scope = "groups"
    base_scopes  = ["basic"]
  }
  mock_outputs_allowed_terraform_commands = ["validate", "plan", "init"]
}
inputs = {
  keycloak_url   = dependency.keycloak.outputs.url
  admin_username = dependency.keycloak.outputs.admin_username
  admin_password = dependency.keycloak.outputs.admin_password
  realm          = dependency.realm.outputs.realm
  issuer         = dependency.realm.outputs.issuer
  groups_scope   = dependency.realm.outputs.groups_scope
  base_scopes    = dependency.realm.outputs.base_scopes
  password_grant = local.org.sso_password_grant
}
