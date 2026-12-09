# Local stand-in for "the AWS organization": one Floci container that emulates every account.
# Only this module talks to Docker; everything else in infra-modules is plain AWS/Kubernetes.
terraform {
  required_version = ">= 1.8"
  required_providers {
    docker = { source = "kreuzwerker/docker", version = "~> 3.6" }
  }
}

provider "docker" {}

variable "name" {
  description = "Prefix for the network, container, volume and every child container Floci launches."
  type        = string
  default     = "cjf"
}
variable "floci_image" {
  type    = string
  default = "floci/floci:2.6.0"
}
variable "bedrock_backend" {
  description = "stub (canned replies, offline) or proxy (forward Converse to an OpenAI-compatible endpoint)."
  type        = string
  default     = "stub"
  validation {
    condition     = contains(["stub", "proxy"], var.bedrock_backend)
    error_message = "bedrock_backend must be stub or proxy."
  }
}
variable "bedrock_proxy_url" {
  type    = string
  default = ""
}
variable "bedrock_proxy_model" {
  type    = string
  default = ""
}
variable "bedrock_proxy_api_key" {
  type      = string
  default   = ""
  sensitive = true
}
variable "base_domain" {
  description = "Ingress suffix. Must resolve to loopback on the host; Floci answers it with its own address in-cluster."
  type        = string
}
variable "http_port" {
  description = "Host port for the emulated ALBs. 80 keeps ingress URLs identical inside and outside the clusters."
  type        = number
  default     = 80
}

variable "network_cidr" {
  description = "Fixed so the bridge gateway is known up front: it is the one address that reaches the published EKS API ports from the host and from pods alike."
  type        = string
  default     = "10.250.0.0/24"
}

resource "docker_network" "this" {
  name = var.name
  ipam_config {
    subnet  = var.network_cidr
    gateway = cidrhost(var.network_cidr, 1)
  }
}

resource "docker_volume" "data" {
  name = "${var.name}-floci-data"
}

resource "docker_image" "floci" {
  name         = var.floci_image
  keep_locally = true
}

resource "docker_container" "floci" {
  name    = "${var.name}-floci"
  image   = docker_image.floci.image_id
  user    = "root"
  restart = "unless-stopped"

  env = concat([
    # One name for the emulator that resolves on the host (loopback) and in pods (Floci's address),
    # so queue URLs, RDS endpoints and webhook URLs it hands out work from both sides.
    "FLOCI_HOSTNAME=floci.${var.base_domain}",
    "FLOCI_SERVICES_RDS_ENDPOINT_HOST=floci.${var.base_domain}",
    "FLOCI_DOCKER_RESOURCE_NAMESPACE=${var.name}",
    "FLOCI_STORAGE_MODE=hybrid",
    "FLOCI_DNS_EXTRA_SUFFIXES=${var.base_domain}",
    # TLS is what lets the EKS Pod Identity admission webhook register; plain HTTP stays available.
    "FLOCI_TLS_ENABLED=true",
    "FLOCI_SERVICES_EKS_DEFAULT_STORAGE_CLASS=true",
    "FLOCI_SERVICES_EKS_KEEP_RUNNING_ON_SHUTDOWN=true",
    # Port ranges moved off Floci's defaults so another Floci on the same Docker daemon cannot collide.
    "FLOCI_SERVICES_EKS_ENDPOINT_HOST=${cidrhost(var.network_cidr, 1)}",
    "FLOCI_SERVICES_EKS_API_SERVER_BASE_PORT=6700",
    "FLOCI_SERVICES_EKS_API_SERVER_MAX_PORT=6749",
    "FLOCI_SERVICES_ECR_REGISTRY_BASE_PORT=5300",
    "FLOCI_SERVICES_ECR_REGISTRY_MAX_PORT=5349",
    "FLOCI_SERVICES_BEDROCK_RUNTIME_BACKEND=${var.bedrock_backend}",
    ], var.bedrock_backend == "proxy" ? [
    "FLOCI_SERVICES_BEDROCK_RUNTIME_PROXY_URL=${var.bedrock_proxy_url}",
    "FLOCI_SERVICES_BEDROCK_RUNTIME_PROXY_DEFAULT_MODEL=${var.bedrock_proxy_model}",
    "FLOCI_SERVICES_BEDROCK_RUNTIME_PROXY_API_KEY=${var.bedrock_proxy_api_key}",
  ] : [])

  networks_advanced {
    name = docker_network.this.name
  }

  ports {
    internal = 4566
    external = 4566
  }
  ports {
    internal = 80
    external = var.http_port
  }

  volumes {
    volume_name    = docker_volume.data.name
    container_path = "/app/data"
  }
  volumes {
    host_path      = "/var/run/docker.sock"
    container_path = "/var/run/docker.sock"
  }

  # Relies on the image's own HEALTHCHECK (the image ships no curl/wget for a custom one).
  wait         = true
  wait_timeout = 120
}

output "endpoint" {
  value = "http://localhost:4566"
}
output "network" {
  value = docker_network.this.name
}
