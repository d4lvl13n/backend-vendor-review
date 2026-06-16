#!/usr/bin/env python3
"""Pre-allocate COA tokens for a SKU list without publishing files.

Reads a SKU list (one SKU per line, '#' for comments, blank lines ignored),
mints one fresh token per SKU, and writes:

  <out-dir>/tokens.csv  -- columns: sku,token,url
  <out-dir>/tokens.txt  -- token per line (suitable for `coa-qr.py --batch`)
  <out-dir>/urls.txt    -- canonical customer URL per line

Tokens are checked for collisions against --coa-dir (defaults to /var/www/coa)
and against tokens minted earlier in the same run. Nothing is written under
--coa-dir; this script does not create any PDF or JSON record.
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from coa_common import (
    CoaError,
    DEFAULT_COA_DIR,
    generate_token,
    token_paths,
)


CANONICAL_BASE_URL = "https://infinitybiolabs.com/coa"


def read_skus(path: Path) -> list[str]:
    if not path.exists() or not path.is_file():
        raise CoaError(f"SKU list does not exist: {path}")
    skus: list[str] = []
    with path.open("r", encoding="utf-8") as handle:
        for raw in handle:
            stripped = raw.strip()
            if not stripped or stripped.startswith("#"):
                continue
            skus.append(stripped)
    if not skus:
        raise CoaError(f"SKU list is empty: {path}")
    return skus


def mint_unique_token(coa_dir: Path, used: set[str]) -> str:
    for _ in range(200):
        token = generate_token()
        if token in used:
            continue
        pdf_path, json_path = token_paths(coa_dir, token)
        if pdf_path.exists() or json_path.exists():
            continue
        used.add(token)
        return token
    raise CoaError("Unable to allocate a fresh COA token after 200 attempts.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", type=Path, required=True, help="Path to SKU list (one per line).")
    parser.add_argument("--out-dir", type=Path, required=True, help="Directory to write tokens.csv/tokens.txt/urls.txt.")
    parser.add_argument(
        "--coa-dir",
        type=Path,
        default=DEFAULT_COA_DIR,
        help="Existing COA directory used only for collision checks (default: /var/www/coa).",
    )
    parser.add_argument(
        "--canonical-base-url",
        default=CANONICAL_BASE_URL,
        help="Customer-facing URL prefix used in the CSV's url column.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        skus = read_skus(args.input.expanduser().resolve())
        coa_dir = args.coa_dir.expanduser().resolve()
        out_dir = args.out_dir.expanduser().resolve()
        out_dir.mkdir(parents=True, exist_ok=True)

        used: set[str] = set()
        rows: list[tuple[str, str, str]] = []
        base = args.canonical_base_url.rstrip("/")
        for sku in skus:
            token = mint_unique_token(coa_dir, used)
            url = f"{base}/{token}"
            rows.append((sku, token, url))

        csv_path = out_dir / "tokens.csv"
        tokens_path = out_dir / "tokens.txt"
        urls_path = out_dir / "urls.txt"
        for path in (csv_path, tokens_path, urls_path):
            if path.exists():
                raise CoaError(f"Refusing to overwrite existing file: {path}")

        with csv_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["sku", "token", "url"])
            writer.writerows(rows)
        with tokens_path.open("w", encoding="utf-8") as handle:
            handle.write("\n".join(token for _, token, _ in rows) + "\n")
        with urls_path.open("w", encoding="utf-8") as handle:
            handle.write("\n".join(url for _, _, url in rows) + "\n")

        print(f"Allocated {len(rows)} tokens.")
        print(f"  {csv_path}")
        print(f"  {tokens_path}")
        print(f"  {urls_path}")
        return 0
    except CoaError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
