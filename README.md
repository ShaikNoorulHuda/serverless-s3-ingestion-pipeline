# URL to Amazon S3 Streamer

Downloads a file from any URL and streams it straight into an Amazon S3 bucket, without
saving it to local disk first. It can also create the bucket. Useful for ingesting
public datasets or documents into a data lake landing zone.

## How it works

```mermaid
flowchart LR
    U["Source URL"] -->|HTTP stream| S["url_to_s3.py"]
    S -->|"boto3 upload_fileobj<br/>multipart, no temp file"| B[("S3 bucket<br/>s3://bucket/key")]
    K["AWS credential chain<br/>env · profile · IAM role"] -.-> S
    style S fill:#0b5d63,color:#fff,stroke:#08454a
```

## Tools and technology

| Area | Technology |
|---|---|
| Language | Python 3, `argparse` CLI |
| Cloud | AWS S3 via boto3 (`head_bucket`, `create_bucket`, `upload_fileobj`) |
| HTTP | requests (streaming download) |
| Security | Standard AWS credential chain, no keys in code |

## Run

```bash
pip install -r requirements.txt
aws configure            # or set AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY, or use an SSO profile
python url_to_s3.py https://example.com/report.pdf my-bucket
python url_to_s3.py https://example.com/data.csv my-bucket --key raw/2024/data.csv
python url_to_s3.py https://example.com/data.csv new-bucket --create-bucket --region eu-west-2
```

Minimum IAM permissions: `s3:PutObject` on the bucket (plus `s3:CreateBucket` and
`s3:ListBucket` when using `--create-bucket`).

## Author

**Noorulhuda Shaik**, AI Engineer · [LinkedIn](https://www.linkedin.com/in/nooruls) · [GitHub](https://github.com/ShaikNoorulHuda)
