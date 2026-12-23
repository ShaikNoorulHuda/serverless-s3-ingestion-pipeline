terraform {
  required_version = ">= 1.6"
  required_providers {
    aws     = { source = "hashicorp/aws", version = "~> 5.0" }
    archive = { source = "hashicorp/archive", version = "~> 2.4" }
  }
}

provider "aws" {
  region = var.region
}

variable "region" {
  type    = string
  default = "eu-west-2"
}

variable "name" {
  type    = string
  default = "lake-ingest"
}

variable "allowed_domains" {
  type        = string
  description = "Comma-separated domains the Lambda may download from"
  default     = "data.gov.uk,ons.gov.uk"
}

# ---------- storage: private, encrypted, versioned, tiered ----------
resource "aws_s3_bucket" "lake" {
  bucket_prefix = "${var.name}-"
}

resource "aws_s3_bucket_public_access_block" "lake" {
  bucket                  = aws_s3_bucket.lake.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "lake" {
  bucket = aws_s3_bucket.lake.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "lake" {
  bucket = aws_s3_bucket.lake.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "aws:kms" }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "lake" {
  bucket = aws_s3_bucket.lake.id
  rule {
    id     = "bronze-to-infrequent-access"
    status = "Enabled"
    filter { prefix = "bronze/" }
    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }
    noncurrent_version_expiration { noncurrent_days = 90 }
  }
}

# ---------- queue with dead-letter queue ----------
resource "aws_sqs_queue" "dlq" {
  name                      = "${var.name}-dlq"
  message_retention_seconds = 1209600
}

resource "aws_sqs_queue" "jobs" {
  name                       = "${var.name}-jobs"
  visibility_timeout_seconds = 360
  redrive_policy             = jsonencode({ deadLetterTargetArn = aws_sqs_queue.dlq.arn, maxReceiveCount = 3 })
}

# ---------- least-privilege role ----------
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
  name               = "${var.name}-lambda"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

data "aws_iam_policy_document" "lambda" {
  statement {
    sid       = "WriteBronzeAndManifests"
    actions   = ["s3:PutObject", "s3:GetObject"]
    resources = ["${aws_s3_bucket.lake.arn}/bronze/*", "${aws_s3_bucket.lake.arn}/manifests/*"]
  }
  statement {
    sid       = "HeadObjectsForDedupe"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.lake.arn]
  }
  statement {
    sid       = "ConsumeQueue"
    actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
    resources = [aws_sqs_queue.jobs.arn]
  }
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["arn:aws:logs:*:*:*"]
  }
}

resource "aws_iam_role_policy" "lambda" {
  role   = aws_iam_role.lambda.id
  policy = data.aws_iam_policy_document.lambda.json
}

# ---------- function ----------
# The Lambda runtime ships boto3 but not requests: vendor it next to the `ingest` package.
resource "terraform_data" "package" {
  triggers_replace = [for f in fileset("${path.module}/../ingest", "*.py") : filesha256("${path.module}/../ingest/${f}")]
  provisioner "local-exec" {
    command = "python -m pip install requests --quiet --upgrade -t ${path.module}/build/pkg && python -c \"import shutil; shutil.copytree('${path.module}/../ingest', '${path.module}/build/pkg/ingest', dirs_exist_ok=True)\""
  }
}

data "archive_file" "code" {
  type        = "zip"
  source_dir  = "${path.module}/build/pkg"
  output_path = "${path.module}/build/ingest.zip"
  depends_on  = [terraform_data.package]
}

resource "aws_lambda_function" "ingest" {
  function_name    = var.name
  role             = aws_iam_role.lambda.arn
  runtime          = "python3.12"
  handler          = "ingest.handler.lambda_handler"
  filename         = data.archive_file.code.output_path
  source_code_hash = data.archive_file.code.output_base64sha256
  timeout          = 300
  memory_size      = 512
  environment {
    variables = {
      BUCKET          = aws_s3_bucket.lake.bucket
      ALLOWED_DOMAINS = var.allowed_domains
      MAX_BYTES       = tostring(200 * 1024 * 1024)
    }
  }
}

resource "aws_lambda_event_source_mapping" "jobs" {
  event_source_arn        = aws_sqs_queue.jobs.arn
  function_name           = aws_lambda_function.ingest.arn
  batch_size              = 10
  function_response_types = ["ReportBatchItemFailures"]
}

output "bucket" { value = aws_s3_bucket.lake.bucket }
output "queue_url" { value = aws_sqs_queue.jobs.url }
