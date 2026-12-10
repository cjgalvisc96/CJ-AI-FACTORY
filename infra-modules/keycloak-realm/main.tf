# The factory realm: who people are and which groups they are in, plus the clients of the tools
# on the hub. Each factory environment adds its own clients with infra-modules/keycloak-clients.
terraform {
  required_version = ">= 1.8"
  required_providers {
    keycloak = { source = "keycloak/keycloak", version = "~> 5.0" }
  }
}

variable "keycloak_url" { type = string }
variable "admin_username" { type = string }
variable "admin_password" {
  type      = string
  sensitive = true
}
variable "base_domain" { type = string }
variable "realm" {
  type    = string
  default = "factory"
}
variable "groups" {
  type = map(string)
  default = {
    admins         = "Factory administrators: policy editor, kill switch"
    approvers      = "May approve gates in non-production environments"
    prod-approvers = "May approve production releases"
    viewers        = "Read-only access"
  }
}
variable "ssl_required" {
  description = "Keycloak's own rule for which requests must use TLS: external, all or none."
  type        = string
  default     = "external"
}

provider "keycloak" {
  url       = var.keycloak_url
  client_id = "admin-cli"
  username  = var.admin_username
  password  = var.admin_password
}

locals {
  argocd_url = "http://argocd.${var.base_domain}"
  gitea_url  = "http://gitea.${var.base_domain}"
  # Keycloak's own scopes a client needs for a usable token, next to the ones defined here.
  base_scopes = ["basic", "profile", "email", "web-origins", "acr"]
}

resource "keycloak_realm" "this" {
  realm                          = var.realm
  display_name                   = "CJ AI Factory"
  enabled                        = true
  ssl_required                   = var.ssl_required
  registration_allowed           = false
  login_with_email_allowed       = true
  registration_email_as_username = true
  reset_password_allowed         = false
  access_token_lifespan          = "15m"
  sso_session_idle_timeout       = "8h"
  password_policy                = "length(12) and upperCase(1) and lowerCase(1) and digits(1)"
}

resource "keycloak_group" "this" {
  for_each = var.groups
  realm_id = keycloak_realm.this.id
  name     = each.key
  attributes = {
    description = each.value
  }
}

# Every client that authorises on group membership asks for this scope.
resource "keycloak_openid_client_scope" "groups" {
  realm_id               = keycloak_realm.this.id
  name                   = "groups"
  description            = "Names of the groups the user is in"
  include_in_token_scope = true
}

resource "keycloak_openid_group_membership_protocol_mapper" "groups" {
  realm_id        = keycloak_realm.this.id
  client_scope_id = keycloak_openid_client_scope.groups.id
  name            = "groups"
  claim_name      = "groups"
  full_path       = false
}

resource "keycloak_openid_client" "argocd" {
  realm_id                        = keycloak_realm.this.id
  client_id                       = "argocd"
  name                            = "Argo CD"
  access_type                     = "CONFIDENTIAL"
  standard_flow_enabled           = true
  root_url                        = local.argocd_url
  base_url                        = "/applications"
  valid_redirect_uris             = ["${local.argocd_url}/auth/callback"]
  valid_post_logout_redirect_uris = ["${local.argocd_url}/*"]
  web_origins                     = [local.argocd_url]
}

resource "keycloak_openid_client" "gitea" {
  realm_id                        = keycloak_realm.this.id
  client_id                       = "gitea"
  name                            = "Gitea"
  access_type                     = "CONFIDENTIAL"
  standard_flow_enabled           = true
  root_url                        = local.gitea_url
  valid_redirect_uris             = ["${local.gitea_url}/user/oauth2/keycloak/callback"]
  valid_post_logout_redirect_uris = ["${local.gitea_url}/*"]
  web_origins                     = [local.gitea_url]
}

resource "keycloak_openid_client_default_scopes" "tools" {
  for_each       = { argocd = keycloak_openid_client.argocd.id, gitea = keycloak_openid_client.gitea.id }
  realm_id       = keycloak_realm.this.id
  client_id      = each.value
  default_scopes = concat(local.base_scopes, [keycloak_openid_client_scope.groups.name])
}

output "realm" { value = keycloak_realm.this.realm }
output "issuer" { value = "${var.keycloak_url}/realms/${keycloak_realm.this.realm}" }
output "groups_scope" { value = keycloak_openid_client_scope.groups.name }
output "base_scopes" { value = local.base_scopes }
output "groups" { value = keys(var.groups) }
output "argocd_client_id" { value = keycloak_openid_client.argocd.client_id }
output "argocd_client_secret" {
  value     = keycloak_openid_client.argocd.client_secret
  sensitive = true
}
output "gitea_client_id" { value = keycloak_openid_client.gitea.client_id }
output "gitea_client_secret" {
  value     = keycloak_openid_client.gitea.client_secret
  sensitive = true
}
