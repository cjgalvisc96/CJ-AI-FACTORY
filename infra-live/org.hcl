locals {
  project      = "cj-ai-factory"
  prefix       = "cjf"
  aws_endpoint = "http://floci.cjf.localtest.me:4566"
  # *.localtest.me is public wildcard DNS for loopback, and Floci is told to answer the same suffix
  # with its own address inside the clusters (FLOCI_DNS_EXTRA_SUFFIXES),
  # so one hostname per ALB works from a browser, from CI and from pods.
  base_domain = "cjf.localtest.me"

  accounts = {
    mgmt           = "100000000001"
    security       = "100000000002"
    shared-tooling = "000000000000" # Floci's default account: the only registry every cluster mirrors.
    factory-dev    = "200000000001"
    factory-prod   = "200000000002"
    app-nonprod    = "300000000001"
    app-prod       = "300000000002"
  }

  # Floci 2.6 creates AMP workspaces but cannot describe their logging configuration, which the
  # provider reads on every refresh. Flip to true on real AWS.
  managed_prometheus = false

  # emulator only: a client that trades a password for a token, so scripts/e2e.sh can act as
  # several people. Set to false on real AWS.
  sso_password_grant = true

  hub_cluster_name = "hub"
  gitea_org        = "factory"
}
