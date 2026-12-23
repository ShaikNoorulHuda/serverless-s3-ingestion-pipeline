"""Run the same ingestion locally.

    BUCKET=my-lake ALLOWED_DOMAINS=data.gov.uk python -m ingest.cli https://data.gov.uk/x.csv --dataset uk_open_data
"""
from __future__ import annotations

import argparse
import json

from .core import ingest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url")
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--bucket")
    args = ap.parse_args()
    print(json.dumps(ingest(args.url, args.dataset, bucket=args.bucket), indent=2))


if __name__ == "__main__":
    main()
