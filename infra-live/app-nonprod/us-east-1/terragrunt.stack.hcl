# A spoke cluster for shipped workloads. Everything inside it is delivered by the hub Argo CD.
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
  values = { cluster_name = "app-nonprod" }
}
unit "eks-addons" {
  source = "${local.units}/eks-addons"
  path   = "eks-addons"
}
unit "argocd-registration" {
  source = "${local.units}/argocd-registration"
  path   = "argocd-registration"
  values = { role = "app" }
}
