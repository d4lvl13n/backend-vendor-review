#!/usr/bin/env python3
"""Shared helpers for COA registry scripts."""

from __future__ import annotations

import json
import os
import re
import secrets
import tempfile
from datetime import date
from pathlib import Path
from typing import Any


# Print-safe Crockford-like alphabet requested for vial labels.
# Excludes I, L, O, U, 0, and 1.
TOKEN_ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"
TOKEN_RE = re.compile(r"^[23456789ABCDEFGHJKMNPQRSTVWXYZ]{12}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

DEFAULT_COA_DIR = Path(os.environ.get("COA_DIR", "/var/www/coa"))
DEFAULT_PUBLIC_BASE_URL = os.environ.get(
    "COA_PUBLIC_BASE_URL",
    "https://api.infinitybiolabs.com/media/coa",
).rstrip("/")

MUTABLE_FIELDS = {"status", "recallReason", "supersededByToken"}
VALID_STATUSES = {"pending", "active", "superseded", "recalled", "shared"}
# Fields that must NOT be present on a pending record — they only make sense
# once a real lab PDF has been published.
PENDING_FORBIDDEN_FIELDS = (
    "pdfUrl",
    "pdfSha256",
    "batchNumber",
    "issuedAt",
    "labName",
    "recallReason",
    "supersededByToken",
)


class CoaError(Exception):
    """Expected operational error."""


def normalize_token(raw: str) -> str:
    token = raw.strip().upper().replace("-", "")
    if not TOKEN_RE.fullmatch(token):
        raise CoaError(
            "Invalid token. Expected 12 chars using 2-9 and A-Z excluding I, L, O, U.",
        )
    return f"{token[:4]}-{token[4:8]}-{token[8:12]}"


def generate_token() -> str:
    raw = "".join(secrets.choice(TOKEN_ALPHABET) for _ in range(12))
    return normalize_token(raw)


def token_paths(coa_dir: Path, token: str) -> tuple[Path, Path]:
    formatted = normalize_token(token)
    return coa_dir / f"{formatted}.pdf", coa_dir / f"{formatted}.json"


def ensure_iso_date(value: str, field_name: str = "issued-at") -> str:
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise CoaError(f"--{field_name} must be an ISO date in YYYY-MM-DD format.") from exc
    return value


def validate_record(record: dict[str, Any]) -> None:
    if not isinstance(record.get("token"), str) or not record["token"].strip():
        raise CoaError("COA JSON is missing required string field: token")
    normalize_token(record["token"])

    status = record.get("status")
    if status not in VALID_STATUSES:
        raise CoaError(f"Invalid status: {status!r}")

    if status == "pending":
        if not isinstance(record.get("peptideName"), str) or not record["peptideName"].strip():
            raise CoaError("Pending COA JSON is missing required string field: peptideName")
        if "reservedAt" in record and record["reservedAt"] is not None:
            ensure_iso_date(record["reservedAt"], "reservedAt")
        for forbidden in PENDING_FORBIDDEN_FIELDS:
            if record.get(forbidden):
                raise CoaError(f"Pending COA record must not include {forbidden}.")
        for optional_field in ("saleorVariantId", "reservedAt"):
            value = record.get(optional_field)
            if value is not None and not isinstance(value, str):
                raise CoaError(f"{optional_field} must be a string when present.")
        return

    if status == "shared":
        # Misprint fallback: many physical labels carry one token. The record
        # intentionally holds no COA data -- the storefront renders a product
        # picker backed by index.json instead of a certificate page.
        if "note" in record and not isinstance(record["note"], str):
            raise CoaError("note must be a string when present.")
        return

    required_string_fields = [
        "token",
        "pdfUrl",
        "pdfSha256",
        "batchNumber",
        "peptideName",
        "issuedAt",
        "status",
    ]
    for field in required_string_fields:
        if not isinstance(record.get(field), str) or not record[field].strip():
            raise CoaError(f"COA JSON is missing required string field: {field}")

    ensure_iso_date(record["issuedAt"], "issuedAt")

    if not SHA256_RE.fullmatch(record["pdfSha256"]):
        raise CoaError("pdfSha256 must be a 64-character lowercase hex string.")

    # Optional multi-PDF list: one entry per lab report attached to this token.
    # Top-level pdfUrl/pdfSha256 remain as the primary (pdfs[0]) for backward
    # compatibility; the storefront prefers pdfs[] when present.
    pdfs = record.get("pdfs")
    if pdfs is not None:
        if not isinstance(pdfs, list) or not pdfs:
            raise CoaError("pdfs must be a non-empty list when present.")
        for i, entry in enumerate(pdfs):
            if not isinstance(entry, dict):
                raise CoaError(f"pdfs[{i}] must be an object.")
            if not isinstance(entry.get("pdfUrl"), str) or not entry["pdfUrl"].strip():
                raise CoaError(f"pdfs[{i}] is missing required string field: pdfUrl")
            if not isinstance(entry.get("pdfSha256"), str) or not SHA256_RE.fullmatch(entry["pdfSha256"]):
                raise CoaError(f"pdfs[{i}].pdfSha256 must be a 64-character lowercase hex string.")
            if entry.get("issuedAt") is not None:
                ensure_iso_date(entry["issuedAt"], f"pdfs[{i}].issuedAt")
            if entry.get("labName") is not None and not isinstance(entry["labName"], str):
                raise CoaError(f"pdfs[{i}].labName must be a string when present.")

    if status == "recalled" and not record.get("recallReason"):
        raise CoaError("recallReason is required when status is recalled.")

    if status == "superseded":
        superseded_by = record.get("supersededByToken")
        if not isinstance(superseded_by, str) or not superseded_by.strip():
            raise CoaError("supersededByToken is required when status is superseded.")
        normalize_token(superseded_by)

    for optional_field in ["labName", "recallReason", "supersededByToken", "saleorVariantId"]:
        value = record.get(optional_field)
        if value is not None and not isinstance(value, str):
            raise CoaError(f"{optional_field} must be a string when present.")


def load_json(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError as exc:
        raise CoaError(f"COA record does not exist: {path}") from exc
    except json.JSONDecodeError as exc:
        raise CoaError(f"COA record is malformed JSON: {path}") from exc

    if not isinstance(data, dict):
        raise CoaError(f"COA record must be a JSON object: {path}")

    validate_record(data)
    return data


def write_json_atomic(path: Path, payload: dict[str, Any], *, overwrite: bool) -> None:
    validate_record(payload)
    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists() and not overwrite:
        raise CoaError(f"Refusing to overwrite existing JSON record: {path}")

    with tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        dir=path.parent,
        prefix=f".{path.name}.",
        delete=False,
    ) as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
        tmp_name = handle.name

    # NamedTemporaryFile defaults to 0600; nginx (www-data) needs world-read.
    os.chmod(tmp_name, 0o644)
    Path(tmp_name).replace(path)


def public_url(base_url: str, token: str, extension: str) -> str:
    return f"{base_url.rstrip('/')}/{normalize_token(token)}.{extension.lstrip('.')}"
