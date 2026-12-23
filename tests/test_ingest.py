import json

import pytest

from conftest import PUBLIC, FakeHTTP
from ingest.core import TooLarge, ingest
from ingest.handler import lambda_handler
from ingest.security import BlockedURL, check_url

URL = "https://data.example.org/files/sales.csv"


def run(s3, http=None, url=URL, dataset="sales"):
    return ingest(url, dataset, bucket="lake", s3=s3, http=http or FakeHTTP(), resolve=PUBLIC)


def test_ingest_writes_object_and_manifest(s3):
    r = run(s3)
    assert r["status"] == "ingested" and r["key"].startswith("bronze/sales/") and r["key"].endswith(".csv")
    obj = s3.get_object(Bucket="lake", Key=r["key"])
    assert obj["Body"].read() == b"id,value\n1,42\n"
    assert obj["Metadata"]["sha256"] == r["sha256"]
    manifests = s3.list_objects_v2(Bucket="lake", Prefix="manifests/sales/")["Contents"]
    assert json.loads(s3.get_object(Bucket="lake", Key=manifests[0]["Key"])["Body"].read())["source_url"] == URL


def test_same_bytes_are_deduplicated(s3):
    first, second = run(s3), run(s3)
    assert second["status"] == "duplicate" and second["key"] == first["key"]
    assert s3.list_objects_v2(Bucket="lake", Prefix="bronze/")["KeyCount"] == 1


def test_size_limit(s3, monkeypatch):
    monkeypatch.setattr("ingest.core.MAX_BYTES", 10)
    with pytest.raises(TooLarge):
        run(s3, http=FakeHTTP(body=b"x" * 100))


def test_redirects_refused(s3):
    with pytest.raises(ValueError, match="redirect"):
        run(s3, http=FakeHTTP(status=302))


@pytest.mark.parametrize("url,ip", [
    ("http://data.example.org/x.csv", "93.184.216.34"),           # not https
    ("https://metadata.internal/latest", "169.254.169.254"),     # cloud metadata endpoint
    ("https://intranet.local/x", "10.0.0.5"),                    # private network
    ("https://localhost/x", "127.0.0.1"),
])
def test_ssrf_guard(url, ip):
    with pytest.raises(BlockedURL):
        check_url(url, resolve=lambda h, p: [(None, None, None, None, (ip, p))])


def test_domain_allowlist(monkeypatch):
    monkeypatch.setenv("ALLOWED_DOMAINS", "ons.gov.uk")
    assert check_url("https://www.ons.gov.uk/data.csv", resolve=PUBLIC) == "www.ons.gov.uk"
    with pytest.raises(BlockedURL):
        check_url("https://evil.example.com/x", resolve=PUBLIC)


def test_sqs_partial_batch_failure(s3):
    event = {"Records": [
        {"messageId": "ok", "body": json.dumps({"url": URL, "dataset": "sales"})},
        {"messageId": "bad", "body": json.dumps({"url": "http://insecure.example/x", "dataset": "sales"})},
    ]}
    out = lambda_handler(event, None, bucket="lake", s3=s3, http=FakeHTTP(), resolve=PUBLIC)
    assert out == {"batchItemFailures": [{"itemIdentifier": "bad"}]}
