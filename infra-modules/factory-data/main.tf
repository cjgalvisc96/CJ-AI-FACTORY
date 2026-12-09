terraform {
  required_version = ">= 1.8"
  required_providers {
    aws    = { source = "hashicorp/aws", version = "~> 6.0" }
    random = { source = "hashicorp/random", version = "~> 3.6" }
  }
}

variable "environment" { type = string }
variable "org_prefix" { type = string }
variable "account_id" { type = string }
variable "vpc_id" { type = string }
variable "vpc_cidr" { type = string }
variable "subnet_ids" { type = list(string) }
variable "aurora_min_acu" {
  description = "Serverless v2 floor. 0 lets non-prod pause when idle instead of billing 24/7."
  type        = number
  default     = 0
}
variable "aurora_max_acu" {
  type    = number
  default = 2
}
variable "deletion_protection" {
  type    = bool
  default = false
}
variable "audit_retention_days" {
  type    = number
  default = 365
}

locals {
  prefix = "factory-${var.environment}"
  buckets = {
    artifacts = "${var.org_prefix}-${local.prefix}-artifacts-${var.account_id}" # specs, logs, SBOMs
    audit     = "${var.org_prefix}-${local.prefix}-audit-${var.account_id}"     # prompts, tool calls, decisions
  }
}

resource "aws_kms_key" "data" {
  description             = "${local.prefix} data at rest"
  enable_key_rotation     = true
  deletion_window_in_days = 7
}

resource "aws_kms_alias" "data" {
  name          = "alias/${local.prefix}-data"
  target_key_id = aws_kms_key.data.key_id
}

# Single table: use cases, stage runs, events, approvals, findings, deployment records.
resource "aws_dynamodb_table" "state" {
  name         = local.prefix
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "PK"
  range_key    = "SK"

  attribute {
    name = "PK"
    type = "S"
  }
  attribute {
    name = "SK"
    type = "S"
  }
  attribute {
    name = "GSI1PK"
    type = "S"
  }
  attribute {
    name = "GSI1SK"
    type = "S"
  }

  global_secondary_index {
    name            = "GSI1"
    hash_key        = "GSI1PK"
    range_key       = "GSI1SK"
    projection_type = "ALL"
  }

  ttl {
    attribute_name = "expiresAt"
    enabled        = true
  }
  stream_enabled   = true
  stream_view_type = "NEW_AND_OLD_IMAGES"

  point_in_time_recovery {
    enabled = true
  }
  server_side_encryption {
    enabled     = true
    kms_key_arn = aws_kms_key.data.arn
  }
  deletion_protection_enabled = var.deletion_protection
}

resource "aws_s3_bucket" "this" {
  for_each = local.buckets
  bucket   = each.value
  # Object lock makes the audit trail immutable; it can only be enabled at creation.
  object_lock_enabled = each.key == "audit"
}

resource "aws_s3_bucket_versioning" "this" {
  for_each = aws_s3_bucket.this
  bucket   = each.value.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "this" {
  for_each = aws_s3_bucket.this
  bucket   = each.value.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.data.arn
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_public_access_block" "this" {
  for_each                = aws_s3_bucket.this
  bucket                  = each.value.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_object_lock_configuration" "audit" {
  bucket = aws_s3_bucket.this["audit"].id
  rule {
    default_retention {
      mode = "GOVERNANCE"
      days = var.audit_retention_days
    }
  }
  depends_on = [aws_s3_bucket_versioning.this]
}

# Logs and transcripts are read rarely after the first weeks: tier them down, and expire
# superseded versions so versioning does not grow storage without bound.
resource "aws_s3_bucket_lifecycle_configuration" "artifacts" {
  bucket = aws_s3_bucket.this["artifacts"].id
  rule {
    id     = "tier-and-expire-noncurrent"
    status = "Enabled"
    filter {}
    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }
    noncurrent_version_expiration {
      noncurrent_days = 90
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
  depends_on = [aws_s3_bucket_versioning.this]
}

resource "random_password" "db" {
  length  = 32
  special = false
}

resource "aws_db_subnet_group" "this" {
  name       = local.prefix
  subnet_ids = var.subnet_ids
}

resource "aws_security_group" "db" {
  name        = "${local.prefix}-aurora"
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

# Policies, tenants, metrics and eval results.
resource "aws_rds_cluster" "this" {
  cluster_identifier        = local.prefix
  engine                    = "aurora-postgresql"
  engine_mode               = "provisioned"
  database_name             = "factory"
  master_username           = "factory"
  master_password           = random_password.db.result
  db_subnet_group_name      = aws_db_subnet_group.this.name
  vpc_security_group_ids    = [aws_security_group.db.id]
  storage_encrypted         = true
  kms_key_id                = aws_kms_key.data.arn
  backup_retention_period   = 7
  deletion_protection       = var.deletion_protection
  skip_final_snapshot       = !var.deletion_protection
  final_snapshot_identifier = var.deletion_protection ? "${local.prefix}-final" : null

  serverlessv2_scaling_configuration {
    min_capacity             = var.aurora_min_acu
    max_capacity             = var.aurora_max_acu
    seconds_until_auto_pause = var.aurora_min_acu == 0 ? 600 : null
  }
}

resource "aws_rds_cluster_instance" "this" {
  identifier         = "${local.prefix}-1"
  cluster_identifier = aws_rds_cluster.this.id
  engine             = aws_rds_cluster.this.engine
  instance_class     = "db.serverless"
}

resource "aws_secretsmanager_secret" "db" {
  name                    = "factory/${var.environment}/database"
  kms_key_id              = aws_kms_key.data.arn
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "db" {
  secret_id = aws_secretsmanager_secret.db.id
  secret_string = jsonencode({
    host     = aws_rds_cluster.this.endpoint
    port     = aws_rds_cluster.this.port
    dbname   = aws_rds_cluster.this.database_name
    username = aws_rds_cluster.this.master_username
    password = random_password.db.result
  })
}

resource "aws_ssm_parameter" "config" {
  name = "/factory/${var.environment}/data"
  type = "String"
  value = jsonencode({
    tableName         = aws_dynamodb_table.state.name
    artifactsBucket   = aws_s3_bucket.this["artifacts"].bucket
    auditBucket       = aws_s3_bucket.this["audit"].bucket
    databaseSecretArn = aws_secretsmanager_secret.db.arn
  })
}

output "table_name" { value = aws_dynamodb_table.state.name }
output "table_arn" { value = aws_dynamodb_table.state.arn }
output "bucket_arns" { value = { for k, b in aws_s3_bucket.this : k => b.arn } }
output "bucket_names" { value = { for k, b in aws_s3_bucket.this : k => b.bucket } }
output "database_secret_arn" { value = aws_secretsmanager_secret.db.arn }
output "kms_key_arn" { value = aws_kms_key.data.arn }
output "config_parameter" { value = aws_ssm_parameter.config.name }
