#!/usr/bin/env python3
"""Regenerate the COA registry index at /var/www/coa/index.json.

The index backs the storefront's product picker for "shared" tokens (label
misprints where many physical vials carry one QR code). It lists every real
token record -- product, batch, token, status -- so a customer landing on a
shared token can find their product's COA page.

Excluded from the index:
  - records with status "shared" (they ARE the picker, not an entry in it)
  - records whose batchNumber/labName marks them as smoke tests (TEST-*)

Run after every coa-publish/coa-reserve/coa-admin mutation, or via cron.
Writes atomically (tmp + rename). Idempotent.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from coa_common import DEFAULT_COA_DIR, normalize_token

INDEX_NAME = "index.json"


def is_smoke_test(record: dict) -> bool:
    batch = (record.get("batchNumber") or "").upper()
    return batch.startswith("TEST-")


def build_index(coa_dir: Path) -> dict:
    entries = []
    for path in sorted(coa_dir.glob("*.json")):
        if path.name == INDEX_NAME:
            continue
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            normalize_token(record.get("token", ""))
        except Exception as exc:  # noqa: BLE001 -- skip junk, keep the index alive
            print(f"WARNING: skipping {path.name}: {exc}", file=sys.stderr)
            continue
        if record.get("status") == "shared" or is_smoke_test(record):
            continue
        entries.append(
            {
                "product": record.get("peptideName"),
                "batch": record.get("batchNumber"),
                "token": record["token"],
                "status": record.get("status"),
            }
        )
    # Active certificates first, then pending reservations, alphabetical inside.
    order = {"active": 0, "superseded": 1, "pending": 2, "recalled": 3}
    entries.sort(key=lambda e: (order.get(e["status"], 9), (e["product"] or "").lower()))
    return {"updatedAt": date.today().isoformat(), "coas": entries}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coa-dir", type=Path, default=DEFAULT_COA_DIR)
    args = parser.parse_args()

    index = build_index(args.coa_dir)
    tmp = args.coa_dir / f".{INDEX_NAME}.tmp"
    tmp.write_text(json.dumps(index, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.chmod(0o644)
    tmp.rename(args.coa_dir / INDEX_NAME)
    print(f"Wrote {args.coa_dir / INDEX_NAME}: {len(index['coas'])} entries.")


if __name__ == "__main__":
    main()
