include "root" {
  path = find_in_parent_folders("root.hcl")
}

terraform {
  source = "${get_repo_root()}/infra-modules//bedrock"
}


inputs = {
  # On-demand list prices per million tokens when this was written. They only feed the cost
  # shown in Insights: check them against the Bedrock price list for your region and update
  # them when the models or the prices change.
  model_prices = {
    "us.anthropic.claude-sonnet-4-5-20250929-v1:0" = { input = 3, output = 15 }
    "us.anthropic.claude-haiku-4-5-20251001-v1:0"  = { input = 1, output = 5 }
  }
}
