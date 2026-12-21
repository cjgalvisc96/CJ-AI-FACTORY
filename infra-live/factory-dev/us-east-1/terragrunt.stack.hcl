# The whole factory environment as one stack. A new environment (or a tenant's own factory)
# is a copy of this file with different values, not a copy of thirteen directories.
locals {
  units = "${get_repo_root()}/infra-live/_units"
}

unit "landing-zone" {
  source = "${local.units}/landing-zone"
  path   = "landing-zone"
}
unit "network" {
  source = "${local.units}/network"
  path   = "network"
  values = { single_nat_gateway = true }
}
unit "eks" {
  source = "${local.units}/eks"
  path   = "eks"
  values = { cluster_name = "factory-dev" }
}
unit "eks-addons" {
  source = "${local.units}/eks-addons"
  path   = "eks-addons"
}
unit "argocd-registration" {
  source = "${local.units}/argocd-registration"
  path   = "argocd-registration"
  values = { role = "factory" }
}
unit "messaging" {
  source = "${local.units}/messaging"
  path   = "messaging"
}
unit "data" {
  source = "${local.units}/data"
  path   = "data"
  values = {
    deletion_protection = false
    aurora_min_acu      = 0
    aurora_max_acu      = 2
  }
}
unit "identity" {
  source = "${local.units}/identity"
  path   = "identity"
}
unit "authorization" {
  source = "${local.units}/authorization"
  path   = "authorization"
  # The autonomy matrix. Raising autonomy is a reviewed change to these four lists (Phase 5).
  # Production release and anything infra- or security-touching always needs a person.
  values = {
    # `verify` is left out on purpose: its gate is the business review and needs a person.
    # `review` is automatic because the developer's merge is the decision it records.
    auto_stages                 = ["intake", "implement", "review"]
    notify_stages               = ["spec"]
    auto_release_environments   = ["dev", "test"]
    notify_release_environments = ["staging"]
  }
}
unit "llm" {
  source = "${local.units}/llm"
  path   = "llm"
}
unit "observability" {
  source = "${local.units}/observability"
  path   = "observability"
}
unit "secrets" {
  source = "${local.units}/secrets"
  path   = "secrets"
}
unit "pod-identity" {
  source = "${local.units}/pod-identity"
  path   = "pod-identity"
}
