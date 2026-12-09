# The emulator itself cannot keep its state inside the emulator, so this one unit uses local state.
terraform {
  source = "${get_repo_root()}/infra-modules//floci-substrate"
}

remote_state {
  backend  = "local"
  generate = { path = "backend.tf", if_exists = "overwrite_terragrunt" }
  config   = { path = "${get_repo_root()}/.local/state/substrate.tfstate" }
}

locals {
  org = read_terragrunt_config(find_in_parent_folders("org.hcl")).locals
}

inputs = {
  name                  = local.org.prefix
  base_domain           = local.org.base_domain
  bedrock_backend       = get_env("CJF_BEDROCK_BACKEND", "stub")
  bedrock_proxy_url     = get_env("CJF_BEDROCK_PROXY_URL", "")
  bedrock_proxy_model   = get_env("CJF_BEDROCK_PROXY_MODEL", "")
  bedrock_proxy_api_key = get_env("CJF_BEDROCK_PROXY_API_KEY", "")
}
