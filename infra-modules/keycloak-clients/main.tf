# What one factory environment needs from the single sign-on: the clients people and programs
# sign in with, and the audience the API accepts. Users and groups belong to the realm.
terraform {
  required_version = ">= 1.8"
  required_providers {
    aws      = { source = "hashicorp/aws", version = "~> 6.0" }
    keycloak = { source = "keycloak/keycloak", version = "~> 5.0" }
  }
}

variable "environment" { type = string }
variable "base_domain" { type = string }
variable "keycloak_url" { type = string }
variable "admin_username" { type = string }
variable "admin_password" {
  type      = string
  sensitive = true
}
variable "realm" { type = string }
variable "issuer" { type = string }
variable "groups_scope" { type = string }
variable "base_scopes" { type = list(string) }
variable "password_grant" {
  description = "Adds a client that trades a user's password for a token, for scripted end-to-end checks. Never on a real environment."
  type        = bool
  default     = false
}

provider "keycloak" {
  url       = var.keycloak_url
  client_id = "admin-cli"
  username  = var.admin_username
  password  = var.admin_password
}

locals {
  prefix      = "factory-${var.environment}"
  audience    = "${local.prefix}-api"
  gui_url     = "http://factory.${var.base_domain}"
  grafana_url = "http://grafana.${var.base_domain}"
  scopes      = concat(var.base_scopes, [var.groups_scope, keycloak_openid_client_scope.api.name])
  api_clients = merge(
    {
      gui = keycloak_openid_client.gui.id
      cli = keycloak_openid_client.cli.id
      m2m = keycloak_openid_client.m2m.id
    },
    var.password_grant ? { e2e = keycloak_openid_client.e2e[0].id } : {},
  )
}

# A token is for this environment's API only when it carries this audience.
resource "keycloak_openid_client_scope" "api" {
  realm_id               = var.realm
  name                   = local.audience
  description            = "Access to the ${var.environment} factory API"
  include_in_token_scope = false
}

resource "keycloak_openid_audience_protocol_mapper" "api" {
  realm_id                 = var.realm
  client_scope_id          = keycloak_openid_client_scope.api.id
  name                     = "audience"
  included_custom_audience = local.audience
}

# The browser application: authorization code with PKCE, no secret.
resource "keycloak_openid_client" "gui" {
  realm_id                        = var.realm
  client_id                       = "${local.prefix}-gui"
  name                            = "Factory (${var.environment})"
  access_type                     = "PUBLIC"
  standard_flow_enabled           = true
  pkce_code_challenge_method      = "S256"
  root_url                        = local.gui_url
  valid_redirect_uris             = ["${local.gui_url}/auth/callback"]
  valid_post_logout_redirect_uris = ["${local.gui_url}/"]
  web_origins                     = [local.gui_url]
}

# The command line: a person approves the sign-in in a browser (device authorization).
resource "keycloak_openid_client" "cli" {
  realm_id                                  = var.realm
  client_id                                 = "${local.prefix}-cli"
  name                                      = "Factory CLI (${var.environment})"
  access_type                               = "PUBLIC"
  standard_flow_enabled                     = false
  oauth2_device_authorization_grant_enabled = true
}

# Programs: SDK, CI and other callers with no person behind them (client credentials).
resource "keycloak_openid_client" "m2m" {
  realm_id                 = var.realm
  client_id                = "${local.prefix}-api-client"
  name                     = "Factory API client (${var.environment})"
  access_type              = "CONFIDENTIAL"
  standard_flow_enabled    = false
  service_accounts_enabled = true
}

resource "keycloak_openid_client" "e2e" {
  count                        = var.password_grant ? 1 : 0
  realm_id                     = var.realm
  client_id                    = "${local.prefix}-e2e"
  name                         = "End-to-end checks (${var.environment})"
  access_type                  = "PUBLIC"
  standard_flow_enabled        = false
  direct_access_grants_enabled = true
}

resource "keycloak_openid_client_default_scopes" "api" {
  for_each       = local.api_clients
  realm_id       = var.realm
  client_id      = each.value
  default_scopes = local.scopes
}

resource "keycloak_openid_client" "grafana" {
  realm_id                        = var.realm
  client_id                       = "${local.prefix}-grafana"
  name                            = "Grafana (${var.environment})"
  access_type                     = "CONFIDENTIAL"
  standard_flow_enabled           = true
  root_url                        = local.grafana_url
  valid_redirect_uris             = ["${local.grafana_url}/login/generic_oauth"]
  valid_post_logout_redirect_uris = ["${local.grafana_url}/*"]
  web_origins                     = [local.grafana_url]
}

resource "keycloak_openid_client_default_scopes" "grafana" {
  realm_id       = var.realm
  client_id      = keycloak_openid_client.grafana.id
  default_scopes = concat(var.base_scopes, [var.groups_scope])
}

resource "aws_secretsmanager_secret" "m2m" {
  name                    = "factory/${var.environment}/api-client"
  description             = "Client-credentials client for SDK/CLI/CI callers"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "m2m" {
  secret_id = aws_secretsmanager_secret.m2m.id
  secret_string = jsonencode({
    client_id     = keycloak_openid_client.m2m.client_id
    client_secret = keycloak_openid_client.m2m.client_secret
  })
}

resource "aws_secretsmanager_secret" "grafana" {
  name                    = "factory/${var.environment}/grafana-sso"
  description             = "Grafana's client at the single sign-on"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "grafana" {
  secret_id = aws_secretsmanager_secret.grafana.id
  secret_string = jsonencode({
    clientId     = keycloak_openid_client.grafana.client_id
    clientSecret = keycloak_openid_client.grafana.client_secret
  })
}

resource "aws_ssm_parameter" "config" {
  name = "/factory/${var.environment}/identity"
  type = "String"
  value = jsonencode({
    issuer      = var.issuer
    jwksUri     = "${var.issuer}/protocol/openid-connect/certs"
    audience    = local.audience
    guiClientId = keycloak_openid_client.gui.client_id
    cliClientId = keycloak_openid_client.cli.client_id
    m2mClientId = keycloak_openid_client.m2m.client_id
  })
}

output "issuer" { value = var.issuer }
output "audience" { value = local.audience }
output "gui_client_id" { value = keycloak_openid_client.gui.client_id }
output "cli_client_id" { value = keycloak_openid_client.cli.client_id }
output "m2m_client_id" { value = keycloak_openid_client.m2m.client_id }
output "m2m_secret_arn" { value = aws_secretsmanager_secret.m2m.arn }
output "e2e_client_id" { value = var.password_grant ? keycloak_openid_client.e2e[0].client_id : "" }
