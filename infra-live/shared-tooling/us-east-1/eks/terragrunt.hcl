include "root" {
  path = find_in_parent_folders("root.hcl")
}
include "common" {
  path = "${get_repo_root()}/infra-live/_envcommon/eks.hcl"
}

inputs = {
  cluster_name = "hub"
}
