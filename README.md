# Serverless S3 Ingestion Pipeline

Lands files from the web in a data-lake **bronze layer** safely and exactly once. You put a job
(`{"url": ..., "dataset": ...}`) on an SQS queue. A Lambda downloads the file through an **SSRF guard**,
names it by its SHA-256 hash (so re-sending the same file changes nothing), stores it encrypted in S3,
and writes a manifest record for lineage. Failed jobs are retried individually and end up in a
dead-letter queue. All infrastructure is Terraform.

This replaces my 2024 "upload a URL to S3" script, which had empty credential variables and no
safety checks. This version is how ingestion feeding analytics and RAG systems is built today.

## Architecture

```mermaid
flowchart LR
    P["Producer<br/>scheduler · app · analyst"] -->|"job JSON"| Q[["SQS queue"]]
    Q --> L["Lambda (Python 3.12)<br/>partial batch failures"]
    Q -.after 3 failures.-> D[["Dead-letter queue"]]
    L --> G{"SSRF guard<br/>https · allow-list · public IP only<br/>no redirects · size cap"}
    G --> W["Source website"]
    L -->|"sha256-named object"| B[("S3 bronze/<br/>KMS · versioned · IA after 30d")]
    L -->|"lineage record"| M[("S3 manifests/<br/>ingest_date=YYYY-MM-DD")]
    style G fill:#0b5d63,color:#fff,stroke:#08454a
```

## What makes it production-grade

| Concern | How it is handled |
|---|---|
| **Security (SSRF)** | HTTPS only, domain allow-list (`ALLOWED_DOMAINS`), DNS checked so the host can't resolve to private, loopback, link-local (e.g. `169.254.169.254` metadata) or reserved addresses; redirects refused so they can't bypass the check |
| **Idempotency** | Object key = SHA-256 of the content: duplicates are detected with `HeadObject` and skipped |
| **Resilience** | SQS + `ReportBatchItemFailures`: one bad URL doesn't fail the batch; 3 attempts, then the DLQ |
| **Limits** | Streaming download with a byte cap (`MAX_BYTES`), spooled to disk above 16 MB |
| **Lineage** | Every object carries `source-url`, `sha256`, `ingested-at` metadata, plus a JSON manifest partitioned by date |
| **Least privilege** | IAM role can only write `bronze/*` and `manifests/*`, read the queue and write logs |
| **Storage hygiene** | Public access blocked, KMS encryption, versioning, lifecycle to Standard-IA, old versions expire |

## Tools and technology

| Area | Technology |
|---|---|
| Compute | AWS Lambda (Python 3.12), SQS event source mapping, dead-letter queue |
| Storage | Amazon S3 (bronze layer + manifests), SSE-KMS, versioning, lifecycle rules |
| Infrastructure as code | Terraform (AWS provider 5.x), `terraform validate` and `fmt` clean |
| Python | boto3, requests (streaming), `ipaddress`/`socket` for the SSRF guard |
| Testing | pytest + **moto** (S3 mocked in memory): storage, manifest, dedupe, size cap, redirects, 4 SSRF cases, allow-list, SQS partial failure (10 tests) |

## Run

```bash
pip install -r requirements.txt
pytest                                    # 10 tests, no AWS account needed

# local run against a real bucket
BUCKET=my-lake ALLOWED_DOMAINS=ons.gov.uk python -m ingest.cli https://www.ons.gov.uk/file.csv --dataset ons

# deploy
cd infra && terraform init && terraform apply -var 'allowed_domains=ons.gov.uk,data.gov.uk'
aws sqs send-message --queue-url "$(terraform output -raw queue_url)" \
  --message-body '{"url":"https://www.ons.gov.uk/file.csv","dataset":"ons"}'
```

Layout in the bucket:

```
bronze/<dataset>/<sha256[:2]>/<sha256>.<ext>
manifests/<dataset>/ingest_date=2026-12-23/<sha256>.json
```

## Author

**Noorulhuda Shaik**, AI Engineer · [LinkedIn](https://www.linkedin.com/in/nooruls) · [GitHub](https://github.com/ShaikNoorulHuda)
