#!/usr/bin/env python3
"""Admin-only COA status updates: recall or supersede."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from coa_common import (
    CoaError,
    DEFAULT_COA_DIR,
    load_json,
    normalize_token,
    token_paths,
    write_json_atomic,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Update mutable status fields on a COA JSON record.")
    parser.add_argument("--coa-dir", type=Path, default=DEFAULT_COA_DIR, help="COA file directory.")

    subparsers = parser.add_subparsers(dest="command", required=True)

    recall = subparsers.add_parser("recall", help="Mark a COA as recalled.")
    recall.add_argument("token", help="COA token to recall.")
    recall.add_argument("--reason", required=True, help="Customer-facing recall reason.")

    supersede = subparsers.add_parser("supersede", help="Mark a COA as superseded by a newer COA.")
    supersede.add_argument("token", help="Old COA token to supersede.")
    supersede.add_argument("--by-token", required=True, help="Newer COA token.")
    supersede.add_argument(
        "--force-recalled",
        action="store_true",
        help="Allow changing a recalled COA to superseded. Intended for admin repair only.",
    )

    return parser.parse_args()


def main() -> int:
    args = parse_args()

    try:
        coa_dir = args.coa_dir.expanduser().resolve()
        token = normalize_token(args.token)
        _pdf_path, json_path = token_paths(coa_dir, token)
        record = load_json(json_path)

        if args.command == "recall":
            reason = args.reason.strip()
            if not reason:
                raise CoaError("--reason cannot be empty.")
            record["status"] = "recalled"
            record["recallReason"] = reason
            record.pop("supersededByToken", None)

        elif args.command == "supersede":
            by_token = normalize_token(args.by_token)
            if by_token == token:
                raise CoaError("A COA cannot supersede itself.")
            if record["status"] == "recalled" and not args.force_recalled:
                raise CoaError(
                    "Refusing to supersede a recalled COA. Use --force-recalled only for admin repair.",
                )

            _new_pdf, new_json = token_paths(coa_dir, by_token)
            if not new_json.exists():
                raise CoaError(f"Superseding token does not exist: {by_token}")

            record["status"] = "superseded"
            record["supersededByToken"] = by_token
            record.pop("recallReason", None)

        else:
            raise CoaError(f"Unknown command: {args.command}")

        write_json_atomic(json_path, record, overwrite=True)

        print(
            json.dumps(
                {
                    "token": token,
                    "status": record["status"],
                    "recallReason": record.get("recallReason"),
                    "supersededByToken": record.get("supersededByToken"),
                    "jsonPath": str(json_path),
                },
                indent=2,
                sort_keys=True,
            ),
        )
        return 0
    except CoaError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
