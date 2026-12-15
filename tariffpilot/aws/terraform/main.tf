# TariffPilot weekly alerts on AWS: S3 + Lambda + EventBridge + SNS.
# Deploy:  terraform init && terraform apply -var="alert_email=you@example.com"
# Cost: a few cents a month (one ~1 s Lambda run per week, tiny S3 objects, one email).

terraform {
  required_version = ">= 1.5"
  required_providers {
    aws     = { source = "hashicorp/aws", version = "~> 5.0" }
    archive = { source = "hashicorp/archive", version = "~> 2.4" }
  }
}

provider "aws" {
  region = var.region
}

data "aws_caller_identity" "me" {}

locals {
  name = "tariffpilot"
  tags = { Project = "TariffPilot", ManagedBy = "terraform" }
}

# ---------- storage: catalog + scenario in, weekly snapshots out ----------
resource "aws_s3_bucket" "data" {
  bucket        = "${local.name}-${data.aws_caller_identity.me.account_id}-${var.region}"
  force_destroy = true
  tags          = local.tags
}

resource "aws_s3_bucket_public_access_block" "data" {
  bucket                  = aws_s3_bucket.data.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "data" {
  bucket = aws_s3_bucket.data.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "data" {
  bucket = aws_s3_bucket.data.id
  rule {
    id     = "expire-old-snapshots"
    status = "Enabled"
    filter { prefix = "snapshots/" }
    expiration { days = 365 }
  }
}

resource "aws_s3_object" "catalog" {
  bucket       = aws_s3_bucket.data.id
  key          = "catalog.json"
  source       = "${path.module}/../sample/catalog.json"
  etag         = filemd5("${path.module}/../sample/catalog.json")
  content_type = "application/json"
}

resource "aws_s3_object" "scenario" {
  bucket       = aws_s3_bucket.data.id
  key          = "scenario.json"
  source       = "${path.module}/../sample/scenario.json"
  etag         = filemd5("${path.module}/../sample/scenario.json")
  content_type = "application/json"
}

# ---------- email ----------
resource "aws_sns_topic" "alerts" {
  name = "${local.name}-alerts"
  tags = local.tags
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email" # AWS sends a confirmation link to this address first
  endpoint  = var.alert_email
}

# ---------- Lambda ----------
data "archive_file" "lambda" {
  type        = "zip"
  output_path = "${path.module}/build/lambda.zip"
  source {
    content  = file("${path.module}/../lambda/handler.py")
    filename = "handler.py"
  }
  source {
    content  = file("${path.module}/../lambda/landed_cost.py")
    filename = "landed_cost.py"
  }
}

data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "lambda" {
  name               = "${local.name}-lambda"
  assume_role_policy = data.aws_iam_policy_document.assume.json
  tags               = local.tags
}

# least privilege: read inputs, write snapshots, publish to one topic, write own logs
data "aws_iam_policy_document" "lambda" {
  statement {
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.data.arn}/catalog.json", "${aws_s3_bucket.data.arn}/scenario.json"]
  }
  statement {
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.data.arn}/snapshots/*"]
  }
  statement {
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerts.arn]
  }
  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.lambda.arn}:*"]
  }
}

resource "aws_iam_role_policy" "lambda" {
  role   = aws_iam_role.lambda.id
  policy = data.aws_iam_policy_document.lambda.json
}

resource "aws_cloudwatch_log_group" "lambda" {
  name              = "/aws/lambda/${local.name}-weekly"
  retention_in_days = 30
  tags              = local.tags
}

resource "aws_lambda_function" "weekly" {
  function_name    = "${local.name}-weekly"
  role             = aws_iam_role.lambda.arn
  runtime          = "python3.12"
  handler          = "handler.lambda_handler"
  filename         = data.archive_file.lambda.output_path
  source_code_hash = data.archive_file.lambda.output_base64sha256
  timeout          = 30
  memory_size      = 128
  environment {
    variables = {
      BUCKET        = aws_s3_bucket.data.id
      SNS_TOPIC_ARN = aws_sns_topic.alerts.arn
    }
  }
  depends_on = [aws_cloudwatch_log_group.lambda]
  tags       = local.tags
}

# ---------- schedule: Mondays 07:00 Pacific ----------
resource "aws_scheduler_schedule" "weekly" {
  name                         = "${local.name}-weekly"
  schedule_expression          = "cron(0 7 ? * MON *)"
  schedule_expression_timezone = "America/Vancouver"
  flexible_time_window { mode = "OFF" }
  target {
    arn      = aws_lambda_function.weekly.arn
    role_arn = aws_iam_role.scheduler.arn
  }
}

data "aws_iam_policy_document" "scheduler_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "scheduler" {
  name               = "${local.name}-scheduler"
  assume_role_policy = data.aws_iam_policy_document.scheduler_assume.json
  tags               = local.tags
}

resource "aws_iam_role_policy" "scheduler" {
  role = aws_iam_role.scheduler.id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "lambda:InvokeFunction", Resource = aws_lambda_function.weekly.arn }]
  })
}
