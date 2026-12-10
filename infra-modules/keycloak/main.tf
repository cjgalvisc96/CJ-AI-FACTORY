# Keycloak is the single sign-on for the factory and every tool around it (the plan's
# Cognito / IAM Identity Center slot, see docs/adr/0009-keycloak-single-sign-on.md).
# Gitea and Argo CD sign people in through it, so like them it is a Terragrunt-owned bootstrap
# add-on on the hub rather than an Argo application.
terraform {
  required_version = ">= 1.8"
  required_providers {
    aws    = { source = "hashicorp/aws", version = "~> 6.0" }
    helm   = { source = "hashicorp/helm", version = "~> 3.0" }
    random = { source = "hashicorp/random", version = "~> 3.6" }
  }
}

variable "cluster_name" { type = string }
variable "cluster_endpoint" { type = string }
variable "cluster_ca" { type = string }
variable "base_domain" { type = string }
variable "vpc_id" { type = string }
variable "vpc_cidr" { type = string }
variable "subnet_ids" { type = list(string) }
variable "chart_version" {
  type    = string
  default = "7.4.0"
}
variable "replicas" {
  type    = number
  default = 1
}
variable "aurora_min_acu" {
  type    = number
  default = 0
}
variable "aurora_max_acu" {
  type    = number
  default = 2
}
variable "deletion_protection" {
  type    = bool
  default = false
}
variable "admin_username" {
  type    = string
  default = "keycloak-admin"
}

provider "helm" {
  kubernetes = {
    host                   = var.cluster_endpoint
    cluster_ca_certificate = base64decode(var.cluster_ca)
    exec = {
      api_version = "client.authentication.k8s.io/v1beta1"
      command     = "aws"
      args        = ["eks", "get-token", "--cluster-name", var.cluster_name]
    }
  }
}

locals {
  name = "keycloak"
  host = "sso.${var.base_domain}"
  url  = "http://${local.host}"
}

resource "random_password" "admin" {
  length  = 24
  special = false
}

resource "random_password" "db" {
  length  = 32
  special = false
}

resource "aws_secretsmanager_secret" "admin" {
  name                    = "shared/keycloak/admin"
  description             = "Keycloak administrator: used by Terragrunt to manage realms and clients, and to break glass"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "admin" {
  secret_id = aws_secretsmanager_secret.admin.id
  secret_string = jsonencode({
    username = var.admin_username
    password = random_password.admin.result
    url      = local.url
  })
}

resource "aws_db_subnet_group" "this" {
  name       = local.name
  subnet_ids = var.subnet_ids
}

resource "aws_security_group" "db" {
  name        = "${local.name}-aurora"
  description = "PostgreSQL from inside the VPC"
  vpc_id      = var.vpc_id
}

resource "aws_vpc_security_group_ingress_rule" "db" {
  security_group_id = aws_security_group.db.id
  cidr_ipv4         = var.vpc_cidr
  ip_protocol       = "tcp"
  from_port         = 5432
  to_port           = 5432
}

# Users, sessions and realm configuration. Keycloak keeps connections open, so this cluster does
# not pause while the pod runs: sign-in is the one thing that has to answer at any hour.
resource "aws_rds_cluster" "this" {
  cluster_identifier        = local.name
  engine                    = "aurora-postgresql"
  engine_mode               = "provisioned"
  database_name             = "keycloak"
  master_username           = "keycloak"
  master_password           = random_password.db.result
  db_subnet_group_name      = aws_db_subnet_group.this.name
  vpc_security_group_ids    = [aws_security_group.db.id]
  storage_encrypted         = true
  backup_retention_period   = 7
  deletion_protection       = var.deletion_protection
  skip_final_snapshot       = !var.deletion_protection
  final_snapshot_identifier = var.deletion_protection ? "${local.name}-final" : null

  serverlessv2_scaling_configuration {
    min_capacity             = var.aurora_min_acu
    max_capacity             = var.aurora_max_acu
    seconds_until_auto_pause = var.aurora_min_acu == 0 ? 600 : null
  }
}

resource "aws_rds_cluster_instance" "this" {
  identifier         = "${local.name}-1"
  cluster_identifier = aws_rds_cluster.this.id
  engine             = aws_rds_cluster.this.engine
  instance_class     = "db.serverless"
}

resource "helm_release" "keycloak" {
  name             = local.name
  namespace        = local.name
  create_namespace = true
  repository       = "https://codecentric.github.io/helm-charts"
  chart            = "keycloakx"
  version          = var.chart_version
  timeout          = 900

  values = [yamlencode({
    fullnameOverride = local.name
    replicas         = var.replicas
    command          = ["/opt/keycloak/bin/kc.sh", "start"]
    http             = { relativePath = "/" }
    proxy            = { mode = "xforwarded" }
    database = {
      vendor   = "postgres"
      hostname = aws_rds_cluster.this.endpoint
      port     = aws_rds_cluster.this.port
      database = aws_rds_cluster.this.database_name
      username = aws_rds_cluster.this.master_username
      password = random_password.db.result
    }
    secrets = {
      admin = { stringData = { username = var.admin_username, password = random_password.admin.result } }
    }
    extraEnv = yamlencode([
      { name = "KC_HOSTNAME", value = local.url },
      { name = "KC_BOOTSTRAP_ADMIN_USERNAME", valueFrom = { secretKeyRef = { name = "${local.name}-admin", key = "username" } } },
      { name = "KC_BOOTSTRAP_ADMIN_PASSWORD", valueFrom = { secretKeyRef = { name = "${local.name}-admin", key = "password" } } },
    ])
    securityContext = {
      runAsUser                = 1000
      runAsNonRoot             = true
      allowPrivilegeEscalation = false
      capabilities             = { drop = ["ALL"] }
    }
    resources = { requests = { cpu = "250m", memory = "768Mi" }, limits = { memory = "1536Mi" } }
    service   = { type = "NodePort" }
    ingress = {
      enabled          = true
      ingressClassName = "alb"
      annotations      = { "alb.ingress.kubernetes.io/healthcheck-path" = "/realms/master" }
      rules            = [{ host = local.host, paths = [{ path = "/", pathType = "Prefix" }] }]
    }
  })]

  depends_on = [aws_rds_cluster_instance.this]
}

output "url" { value = local.url }
output "host" { value = local.host }
output "admin_username" { value = var.admin_username }
output "admin_password" {
  value     = random_password.admin.result
  sensitive = true
}
output "admin_secret_arn" { value = aws_secretsmanager_secret.admin.arn }
