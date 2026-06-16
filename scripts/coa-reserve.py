#!/usr/bin/env python3
"""Reserve pre-allocated COA tokens by writing pending JSON sidecars.

Each row in the input CSV (sku,token[,url] — output of coa-allocate.py) becomes
a {TOKEN}.json record at --coa-dir with:

    {
      "token": "XXXX-XXXX-XXXX",
      "peptideName": "<sku>",
      "status": "pending",
      "reservedAt": "<ISO date>"
    }

No PDF is written. Storefront UI can read status:"pending" and render a
"COA pending — check back once batch is released" state.

Refuses to overwrite if either {TOKEN}.pdf or {TOKEN}.json already exists.
"""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import date
from pathlib import Path

from coa_common import (
    CoaError,
    DEFAULT_COA_DIR,
    ensure_iso_date,
    normalize_token,
    token_paths,
    write_json_atomic,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--input",
        type=Path,
        required=True,
        help="CSV with at least sku,token columns (output of coa-allocate.py).",
    )
    parser.add_argument(
        "--coa-dir",
        type=Path,
        default=DEFAULT_COA_DIR,
        help="COA file directory (default: /var/www/coa).",
    )
    parser.add_argument(
        "--reserved-at",
        default=date.today().isoformat(),
        help="ISO date written to reservedAt (default: today UTC).",
    )
    return parser.parse_args()


def read_rows(path: Path) -> list[tuple[str, str]]:
    if not path.exists() or not path.is_file():
        raise CoaError(f"CSV does not exist: {path}")
    rows: list[tuple[str, str]] = []
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not {"sku", "token"}.issubset(reader.fieldnames):
            raise CoaError(
                f"CSV must have sku and token columns. Got: {reader.fieldnames}",
            )
        for row in reader:
            sku = (row.get("sku") or "").strip()
            token = (row.get("token") or "").strip()
            if not sku or not token:
                continue
            rows.append((sku, token))
    if not rows:
        raise CoaError(f"CSV has no usable rows: {path}")
    return rows


def main() -> int:
    args = parse_args()
    try:
        coa_dir = args.coa_dir.expanduser().resolve()
        coa_dir.mkdir(parents=True, exist_ok=True)
        reserved_at = ensure_iso_date(args.reserved_at, "reserved-at")
        rows = read_rows(args.input.expanduser().resolve())

        # Pre-flight: no destination may already exist. Fail loudly before
        # writing anything to avoid a half-applied reservation set.
        prepared: list[tuple[str, str, Path]] = []
        for sku, raw_token in rows:
            token = normalize_token(raw_token)
            pdf_path, json_path = token_paths(coa_dir, token)
            if pdf_path.exists():
                raise CoaError(f"Refusing to reserve {token}: {pdf_path.name} already exists.")
            if json_path.exists():
                raise CoaError(f"Refusing to reserve {token}: {json_path.name} already exists.")
            prepared.append((sku, token, json_path))

        for sku, token, json_path in prepared:
            record = {
                "token": token,
                "peptideName": sku,
                "status": "pending",
                "reservedAt": reserved_at,
            }
            write_json_atomic(json_path, record, overwrite=False)

        print(f"Reserved {len(prepared)} pending COA tokens at {coa_dir}.")
        return 0
    except CoaError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
