import os

import boto3
import pytest
from moto import mock_aws

PUBLIC = lambda host, port: [(None, None, None, None, ("93.184.216.34", port))]


class FakeResponse:
    def __init__(self, body: bytes, status: int = 200, ctype: str = "text/csv"):
        self.body, self.status_code, self.headers = body, status, {"Content-Type": ctype}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def iter_content(self, chunk_size):
        for i in range(0, len(self.body), chunk_size):
            yield self.body[i:i + chunk_size]


class FakeHTTP:
    def __init__(self, body=b"id,value\n1,42\n", **kw):
        self.response = FakeResponse(body, **kw)
        self.calls = 0

    def get(self, url, **_):
        self.calls += 1
        return self.response


@pytest.fixture
def s3():
    os.environ.update(AWS_ACCESS_KEY_ID="test", AWS_SECRET_ACCESS_KEY="test", AWS_DEFAULT_REGION="eu-west-2")
    with mock_aws():
        client = boto3.client("s3", region_name="eu-west-2")
        client.create_bucket(Bucket="lake", CreateBucketConfiguration={"LocationConstraint": "eu-west-2"})
        yield client
