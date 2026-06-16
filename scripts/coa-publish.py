#!/usr/bin/env python3
"""Publish an immutable COA PDF + JSON record."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from coa_common import (
    CoaError,
    DEFAULT_COA_DIR,
    DEFAULT_PUBLIC_BASE_URL,
    ensure_iso_date,
    generate_token,
    normalize_token,
    public_url,
    token_paths,
    write_json_atomic,
)


MAX_PDF_BYTES = 10 * 1024 * 1024


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def assert_pdf_header(path: Path) -> None:
    with path.open("rb") as handle:
        header = handle.read(5)
    if header != b"%PDF-":
        raise CoaError("Input file does not look like a PDF; missing %PDF- header.")


def allocate_token(coa_dir: Path) -> tuple[str, Path, Path]:
    for _ in range(100):
        token = generate_token()
        pdf_path, json_path = token_paths(coa_dir, token)
        if not pdf_path.exists() and not json_path.exists():
            return token, pdf_path, json_path
    raise CoaError("Unable to allocate a fresh COA token after 100 attempts.")


def use_explicit_token(coa_dir: Path, raw_token: str) -> tuple[str, Path, Path, bool]:
    token = normalize_token(raw_token)
    pdf_path, json_path = token_paths(coa_dir, token)
    if pdf_path.exists():
        raise CoaError(
            f"Refusing to publish at token {token}: "
            f"{pdf_path.name} already exists in {coa_dir}.",
        )
    replacing_pending = False
    if json_path.exists():
        try:
            with json_path.open("r", encoding="utf-8") as handle:
                existing = json.load(handle)
        except json.JSONDecodeError as exc:
            raise CoaError(f"Existing record at {json_path} is malformed JSON: {exc}") from exc
        if not isinstance(existing, dict) or existing.get("status") != "pending":
            raise CoaError(
                f"Refusing to publish at token {token}: "
                f"existing JSON record is not pending (status={existing.get('status') if isinstance(existing, dict) else None!r}).",
            )
        replacing_pending = True
    return token, pdf_path, json_path, replacing_pending


def saleor_graphql(api_url: str, token: str, query: str, variables: dict[str, Any]) -> dict[str, Any]:
    request = urllib.request.Request(
        api_url,
        data=json.dumps({"query": query, "variables": variables}).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise CoaError(f"Saleor metadata write failed: HTTP {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise CoaError(f"Saleor metadata write failed: {exc.reason}") from exc

    if payload.get("errors"):
        raise CoaError(f"Saleor metadata write failed: {payload['errors']}")
    return payload


def update_saleor_latest_token(variant_id: str, latest_token: str) -> None:
    api_url = os.environ.get("SALEOR_API_URL") or os.environ.get("NEXT_PUBLIC_SALEOR_API_URL")
    app_token = os.environ.get("SALEOR_APP_TOKEN")

    if not api_url or not app_token:
        raise CoaError("SALEOR_API_URL and SALEOR_APP_TOKEN are required for --saleor-variant-id.")

    mutation = """
    mutation UpdateCoaMetadata($id: ID!, $input: [MetadataInput!]!) {
      updateMetadata(id: $id, input: $input) {
        errors {
          field
          message
          code
        }
      }
    }
    """
    payload = saleor_graphql(
        api_url,
        app_token,
        mutation,
        {
            "id": variant_id,
            "input": [{"key": "latest_coa_token", "value": latest_token}],
        },
    )
    errors = payload.get("data", {}).get("updateMetadata", {}).get("errors") or []
    if errors:
        raise CoaError(f"Saleor metadata write failed: {errors}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Publish an immutable COA PDF and JSON record.")
    parser.add_argument("pdf", type=Path, help="Path to the lab-issued PDF.")
    parser.add_argument("--peptide", required=True, help="Peptide/product name shown to customers.")
    parser.add_argument("--batch", required=True, help="Batch number shown to customers.")
    parser.add_argument("--issued-at", required=True, help="Lab issue date in YYYY-MM-DD format.")
    parser.add_argument("--lab-name", help="Optional lab name shown to customers.")
    parser.add_argument("--saleor-variant-id", help="Optional Saleor ProductVariant ID for latest_coa_token.")
    parser.add_argument(
        "--token",
        help="Pre-allocated token to publish at (e.g. for labels printed before COA was issued). "
             "Refuses to publish if the token's PDF or JSON already exists.",
    )
    parser.add_argument("--coa-dir", type=Path, default=DEFAULT_COA_DIR, help="COA file directory.")
    parser.add_argument(
        "--public-base-url",
        default=DEFAULT_PUBLIC_BASE_URL,
        help="Public URL prefix for COA files.",
    )
    parser.add_argument(
        "--allow-large",
        action="store_true",
        help="Allow PDFs larger than 10 MB after printing a warning.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    try:
        pdf_source = args.pdf.expanduser().resolve()
        if not pdf_source.exists() or not pdf_source.is_file():
            raise CoaError(f"PDF does not exist: {pdf_source}")
        if pdf_source.suffix.lower() != ".pdf":
            raise CoaError("Input file must have a .pdf extension.")
        assert_pdf_header(pdf_source)

        pdf_size = pdf_source.stat().st_size
        if pdf_size > MAX_PDF_BYTES and not args.allow_large:
            raise CoaError(
                f"PDF is {pdf_size / 1024 / 1024:.1f} MB. Limit is 10 MB; use --allow-large to bypass.",
            )
        if pdf_size > MAX_PDF_BYTES:
            print(
                f"WARNING: publishing large PDF ({pdf_size / 1024 / 1024:.1f} MB).",
                file=sys.stderr,
            )

        issued_at = ensure_iso_date(args.issued_at)
        coa_dir = args.coa_dir.expanduser().resolve()
        coa_dir.mkdir(parents=True, exist_ok=True)
        if args.token:
            token, pdf_path, json_path, replacing_pending = use_explicit_token(coa_dir, args.token)
        else:
            token, pdf_path, json_path = allocate_token(coa_dir)
            replacing_pending = False

        # Copy before hashing so the recorded hash describes exactly what is served.
        with pdf_path.open("xb") as destination:
            with pdf_source.open("rb") as source:
                shutil.copyfileobj(source, destination)

        record: dict[str, Any] = {
            "token": token,
            "pdfUrl": public_url(args.public_base_url, token, "pdf"),
            "pdfSha256": sha256_file(pdf_path),
            "batchNumber": args.batch.strip(),
            "peptideName": args.peptide.strip(),
            "issuedAt": issued_at,
            "status": "active",
        }

        if args.lab_name:
            record["labName"] = args.lab_name.strip()
        if args.saleor_variant_id:
            record["saleorVariantId"] = args.saleor_variant_id.strip()

        write_json_atomic(json_path, record, overwrite=replacing_pending)

        saleor_warning = None
        if args.saleor_variant_id:
            try:
                update_saleor_latest_token(args.saleor_variant_id.strip(), token)
            except CoaError as exc:
                saleor_warning = str(exc)

        output = {
            "token": token,
            "customerUrl": f"https://infinitybiolabs.com/coa/{token}",
            "pdfPath": str(pdf_path),
            "jsonPath": str(json_path),
            "pdfUrl": record["pdfUrl"],
            "jsonUrl": public_url(args.public_base_url, token, "json"),
            "pdfSha256": record["pdfSha256"],
        }
        print(json.dumps(output, indent=2, sort_keys=True))

        if saleor_warning:
            print(f"WARNING: {saleor_warning}", file=sys.stderr)

        return 0
    except CoaError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except FileExistsError as exc:
        print(f"ERROR: Refusing to overwrite existing file: {exc.filename}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
