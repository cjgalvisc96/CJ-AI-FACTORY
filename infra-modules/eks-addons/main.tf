# Cluster add-ons that must exist before Argo CD can run anything (section 3 of the plan):
# the ALB IngressClass Auto Mode expects you to create. Everything else in-cluster is Argo's.
terraform {
  required_version = ">= 1.8"
  required_providers {
    aws  = { source = "hashicorp/aws", version = "~> 6.0" }
    helm = { source = "hashicorp/helm", version = "~> 3.0" }
  }
}

variable "cluster_name" { type = string }
variable "cluster_endpoint" { type = string }
variable "cluster_ca" { type = string }
variable "public_subnet_ids" {
  description = "Subnets internet-facing ALBs are placed in (one per AZ)."
  type        = list(string)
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

resource "helm_release" "bootstrap" {
  name      = "cluster-bootstrap"
  namespace = "kube-system"
  chart     = "${path.module}/chart"
  values    = [yamlencode({ albSubnetIds = var.public_subnet_ids })]
}

output "ingress_class" { value = "alb" }
