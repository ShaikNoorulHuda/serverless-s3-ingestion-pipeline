"""Stream a file from a URL straight into an Amazon S3 bucket (optionally creating the bucket).

Credentials come from the standard AWS chain (environment variables, ~/.aws/credentials,
an SSO profile or an IAM role) - never from the code.

Usage:
    python url_to_s3.py https://example.com/report.pdf my-bucket
    python url_to_s3.py https://example.com/report.pdf my-bucket --key reports/2024/report.pdf
    python url_to_s3.py https://example.com/data.csv my-new-bucket --create-bucket --region eu-west-2
"""
from __future__ import annotations

import argparse
import os
from urllib.parse import urlparse

import boto3
import requests
from botocore.exceptions import ClientError


def ensure_bucket(s3, bucket: str, region: str) -> None:
    try:
        s3.head_bucket(Bucket=bucket)
        return
    except ClientError as e:
        if e.response["Error"]["Code"] not in ("404", "NoSuchBucket"):
            raise
    kwargs = {"Bucket": bucket}
    if region != "us-east-1":  # us-east-1 must not send a LocationConstraint
        kwargs["CreateBucketConfiguration"] = {"LocationConstraint": region}
    s3.create_bucket(**kwargs)
    print(f"Created bucket {bucket} in {region}")


def url_to_s3(url: str, bucket: str, key: str | None = None, region: str = "us-east-1",
              create_bucket: bool = False) -> str:
    """Upload the response body of `url` to s3://bucket/key without saving it to disk."""
    key = key or os.path.basename(urlparse(url).path) or "download"
    s3 = boto3.client("s3", region_name=region)
    if create_bucket:
        ensure_bucket(s3, bucket, region)
    with requests.get(url, stream=True, timeout=60) as r:
        r.raise_for_status()
        r.raw.decode_content = True
        extra = {"ContentType": r.headers["Content-Type"]} if "Content-Type" in r.headers else {}
        s3.upload_fileobj(r.raw, bucket, key, ExtraArgs=extra)
    return f"s3://{bucket}/{key}"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url")
    ap.add_argument("bucket")
    ap.add_argument("--key", help="object key; defaults to the file name in the URL")
    ap.add_argument("--region", default=os.environ.get("AWS_REGION", "us-east-1"))
    ap.add_argument("--create-bucket", action="store_true")
    args = ap.parse_args()
    print("Uploaded to", url_to_s3(args.url, args.bucket, args.key, args.region, args.create_bucket))


if __name__ == "__main__":
    main()
