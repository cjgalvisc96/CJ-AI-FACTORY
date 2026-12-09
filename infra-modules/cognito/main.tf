# API clients (client-credentials) and, locally, the workforce directory. On real AWS the
# workforce signs in through IAM Identity Center federated into this pool.
variable "environment" { type = string }
variable "base_domain" { type = string }
variable "groups" {
  type = map(string)
  default = {
    admins         = "Factory administrators: policy editor, kill switch"
    approvers      = "May approve gates in non-production environments"
    prod-approvers = "May approve production releases"
    viewers        = "Read-only access"
  }
}

locals {
  prefix = "factory-${var.environment}"
}

resource "aws_cognito_user_pool" "this" {
  name                     = local.prefix
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]
  mfa_configuration        = "OFF"

  password_policy {
    minimum_length    = 12
    require_lowercase = true
    require_uppercase = true
    require_numbers   = true
    require_symbols   = false
  }
  admin_create_user_config {
    allow_admin_create_user_only = true
  }
}

resource "aws_cognito_user_pool_domain" "this" {
  domain       = local.prefix
  user_pool_id = aws_cognito_user_pool.this.id
}

resource "aws_cognito_resource_server" "api" {
  identifier   = "factory"
  name         = "Factory API"
  user_pool_id = aws_cognito_user_pool.this.id

  scope {
    scope_name        = "read"
    scope_description = "Read use cases, findings and metrics"
  }
  scope {
    scope_name        = "write"
    scope_description = "Submit use cases and feedback"
  }
}

resource "aws_cognito_user_group" "this" {
  for_each     = var.groups
  name         = each.key
  description  = each.value
  user_pool_id = aws_cognito_user_pool.this.id
}

resource "aws_cognito_user_pool_client" "gui" {
  name                                 = "gui"
  user_pool_id                         = aws_cognito_user_pool.this.id
  generate_secret                      = false
  explicit_auth_flows                  = ["ALLOW_ADMIN_USER_PASSWORD_AUTH", "ALLOW_USER_SRP_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "email", "profile"]
  supported_identity_providers         = ["COGNITO"]
  callback_urls                        = ["http://factory.${var.base_domain}/auth/callback"]
  logout_urls                          = ["http://factory.${var.base_domain}/"]
  access_token_validity                = 1
  id_token_validity                    = 1
}

resource "aws_cognito_user_pool_client" "m2m" {
  name                                 = "api-client"
  user_pool_id                         = aws_cognito_user_pool.this.id
  generate_secret                      = true
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["client_credentials"]
  allowed_oauth_scopes                 = ["factory/read", "factory/write"]
  supported_identity_providers         = ["COGNITO"]
  depends_on                           = [aws_cognito_resource_server.api]
}

resource "aws_secretsmanager_secret" "m2m" {
  name                    = "factory/${var.environment}/api-client"
  description             = "Client-credentials app client for SDK/CLI/CI callers"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "m2m" {
  secret_id = aws_secretsmanager_secret.m2m.id
  secret_string = jsonencode({
    client_id     = aws_cognito_user_pool_client.m2m.id
    client_secret = aws_cognito_user_pool_client.m2m.client_secret
  })
}

resource "aws_ssm_parameter" "config" {
  name = "/factory/${var.environment}/identity"
  type = "String"
  value = jsonencode({
    userPoolId  = aws_cognito_user_pool.this.id
    guiClientId = aws_cognito_user_pool_client.gui.id
    m2mClientId = aws_cognito_user_pool_client.m2m.id
  })
}

output "user_pool_id" { value = aws_cognito_user_pool.this.id }
output "user_pool_arn" { value = aws_cognito_user_pool.this.arn }
output "gui_client_id" { value = aws_cognito_user_pool_client.gui.id }
output "m2m_client_id" { value = aws_cognito_user_pool_client.m2m.id }
output "m2m_secret_arn" { value = aws_secretsmanager_secret.m2m.arn }
