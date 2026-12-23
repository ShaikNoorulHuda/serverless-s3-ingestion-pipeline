"""AWS Lambda entry point.

Accepts either a direct invocation  {"url": "...", "dataset": "..."}
or an SQS batch (each message body is that JSON). For SQS it returns partial batch failures, so only the
failed messages are retried and eventually land in the dead-letter queue.
"""
from __future__ import annotations

import json
import logging

from .core import ingest

log = logging.getLogger()
log.setLevel(logging.INFO)


def lambda_handler(event, context=None, **deps):
    if "Records" not in event:
        result = ingest(event["url"], event["dataset"], **deps)
        log.info(json.dumps(result))
        return result

    failures = []
    for record in event["Records"]:
        try:
            body = json.loads(record["body"])
            log.info(json.dumps(ingest(body["url"], body["dataset"], **deps)))
        except Exception as e:  # report, don't crash the whole batch
            log.error(json.dumps({"messageId": record["messageId"], "error": f"{type(e).__name__}: {e}"}))
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}
