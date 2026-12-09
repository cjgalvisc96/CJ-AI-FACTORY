include "root" {
  path = find_in_parent_folders("root.hcl")
}

terraform {
  source = "${get_repo_root()}/infra-modules//verified-permissions"
}
inputs = {
  auto_stages                 = values.auto_stages
  notify_stages               = values.notify_stages
  auto_release_environments   = values.auto_release_environments
  notify_release_environments = values.notify_release_environments
}
