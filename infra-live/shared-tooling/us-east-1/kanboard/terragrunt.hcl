include "root" {
  path = find_in_parent_folders("root.hcl")
}
include "hub" {
  path = "${get_repo_root()}/infra-live/_envcommon/hub-k8s.hcl"
}
terraform {
  source = "${get_repo_root()}/infra-modules//kanboard"
}
