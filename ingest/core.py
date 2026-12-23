"""Download -> hash -> dedupe -> store in the bronze layer -> write a manifest record."""
from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import tempfile
from datetime import datetime, timezone
from urllib.parse import urlparse

import boto3
import requests
from botocore.exceptions import ClientError

from .security import check_url

MAX_BYTES = int(os.environ.get("MAX_BYTES", 200 * 1024 * 1024))


class TooLarge(ValueError):
    pass


def _ext(url: str, content_type: str | None) -> str:
    path_ext = os.path.splitext(urlparse(url).path)[1].lower()
    if path_ext:
        return path_ext
    return mimetypes.guess_extension((content_type or "").split(";")[0].strip()) or ".bin"


def _exists(s3, bucket: str, key: str) -> bool:
    try:
        s3.head_object(Bucket=bucket, Key=key)
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
            return False
        raise


def ingest(url: str, dataset: str, bucket: str | None = None, s3=None, http=requests,
           resolve=None, now: datetime | None = None) -> dict:
    """Content-addressed, idempotent ingestion. Re-ingesting identical bytes is a no-op."""
    bucket = bucket or os.environ["BUCKET"]
    s3 = s3 or boto3.client("s3")
    check_url(url, **({"resolve": resolve} if resolve else {}))
    if not dataset.replace("-", "").replace("_", "").isalnum():
        raise ValueError("dataset must be alphanumeric with - or _")
    now = now or datetime.now(timezone.utc)

    sha, size = hashlib.sha256(), 0
    with http.get(url, stream=True, timeout=(5, 60), allow_redirects=False) as r:
        if 300 <= r.status_code < 400:
            raise ValueError("redirects are not followed (they could bypass the SSRF guard)")
        r.raise_for_status()
        content_type = r.headers.get("Content-Type", "application/octet-stream")
        with tempfile.SpooledTemporaryFile(max_size=16 * 1024 * 1024) as buf:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                size += len(chunk)
                if size > MAX_BYTES:
                    raise TooLarge(f"response larger than {MAX_BYTES} bytes")
                sha.update(chunk)
                buf.write(chunk)
            digest = sha.hexdigest()
            key = f"bronze/{dataset}/{digest[:2]}/{digest}{_ext(url, content_type)}"
            if _exists(s3, bucket, key):
                return {"status": "duplicate", "bucket": bucket, "key": key, "sha256": digest, "bytes": size}
            buf.seek(0)
            s3.upload_fileobj(buf, bucket, key, ExtraArgs={
                "ContentType": content_type,
                "Metadata": {"source-url": url[:1024], "sha256": digest, "ingested-at": now.isoformat()}})

    record = {"dataset": dataset, "source_url": url, "bucket": bucket, "key": key, "sha256": digest,
              "bytes": size, "content_type": content_type, "ingested_at": now.isoformat()}
    s3.put_object(Bucket=bucket, Key=f"manifests/{dataset}/ingest_date={now:%Y-%m-%d}/{digest}.json",
                  Body=json.dumps(record).encode(), ContentType="application/json")
    return {"status": "ingested", **record}
