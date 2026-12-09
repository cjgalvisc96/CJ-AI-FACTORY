# Root Terragrunt configuration shared by every unit in every account.
#
# Target: Floci (local AWS emulator) standing in for the AWS organization.
# What changes for real AWS: drop local.emulator_env, replace the static deployer
# keys with `iam_role = "arn:aws:iam::<id>:role/terragrunt-deployer"` assumed via
# CI OIDC, and remove use_path_style. Nothing in infra-modules changes.
locals {
  account = read_terragrunt_config(find_in_parent_folders("account.hcl")).locals
  region  = read_terragrunt_config(find_in_parent_folders("region.hcl")).locals
  org     = read_terragrunt_config(find_in_parent_folders("org.hcl")).locals

  # Deployer keys are minted per account by scripts/bootstrap-accounts.sh (Floci accepts
  # the 12-digit account id as a root access key, which is what the fallback uses).
  creds_file = "${get_repo_root()}/.local/creds/${local.account.name}.json"
  creds = try(jsondecode(file(local.creds_file)), {
    access_key_id     = local.account.account_id
    secret_access_key = "bootstrap"
  })

  emulator_env = {
    AWS_ENDPOINT_URL          = local.org.aws_endpoint
    AWS_ACCESS_KEY_ID         = local.creds.access_key_id
    AWS_SECRET_ACCESS_KEY     = local.creds.secret_access_key
    AWS_REGION                = local.region.name
    AWS_DEFAULT_REGION        = local.region.name
    AWS_EC2_METADATA_DISABLED = "true"
  }

  tags = {
    managed-by = "terragrunt"
    account    = local.account.name
    project    = local.org.project
    env        = local.account.env
  }
}

terraform {
  extra_arguments "emulator" {
    commands = get_terraform_commands_that_need_vars()
    env_vars = local.emulator_env
  }
  extra_arguments "emulator_state" {
    commands = ["init", "output", "state", "providers", "validate", "force-unlock", "show"]
    env_vars = local.emulator_env
  }
}

remote_state {
  backend  = "s3"
  generate = { path = "backend.tf", if_exists = "overwrite_terragrunt" }
  config = {
    bucket         = "${local.org.prefix}-tfstate-${local.account.account_id}-${local.region.name}"
    key            = "${path_relative_to_include()}/tofu.tfstate"
    region         = local.region.name
    encrypt        = true
    use_lockfile   = true
    use_path_style = true
    access_key     = local.creds.access_key_id
    secret_key     = local.creds.secret_access_key
    endpoints      = { s3 = local.org.aws_endpoint, sts = local.org.aws_endpoint, iam = local.org.aws_endpoint }

    skip_credentials_validation = true
    skip_metadata_api_check     = true
    skip_requesting_account_id  = true
  }
}

generate "provider" {
  path      = "provider.tf"
  if_exists = "overwrite_terragrunt"
  contents  = <<-EOT
    provider "aws" {
      region              = "${local.region.name}"
      allowed_account_ids = ["${local.account.account_id}"]
      s3_use_path_style   = true

      default_tags {
        tags = ${jsonencode(local.tags)}
      }
    }
  EOT
}

inputs = {
  org_prefix   = local.org.prefix
  account_name = local.account.name
  account_id   = local.account.account_id
  environment  = local.account.env
  region       = local.region.name
  aws_endpoint = local.org.aws_endpoint
  base_domain  = local.org.base_domain
}
