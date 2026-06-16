#!/usr/bin/env python3
"""Generate print-ready QR PNGs for COA tokens."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from urllib.parse import urlparse

from coa_common import CoaError, normalize_token


CANONICAL_BASE_URL = "https://infinitybiolabs.com/coa"


def canonical_url(value: str) -> tuple[str, str]:
    raw = value.strip()
    if not raw:
        raise CoaError("Empty token/URL input.")

    parsed = urlparse(raw)
    if parsed.scheme and parsed.netloc:
        token = Path(parsed.path).name
    else:
        token = raw

    formatted = normalize_token(token)
    return formatted, f"{CANONICAL_BASE_URL}/{formatted}"


def read_inputs(args: argparse.Namespace) -> list[str]:
    values: list[str] = []
    if args.batch:
        with args.batch.open("r", encoding="utf-8") as handle:
            for line in handle:
                stripped = line.strip()
                if stripped and not stripped.startswith("#"):
                    values.append(stripped)
    values.extend(args.tokens)
    if not values:
        raise CoaError("Provide a token/URL or --batch file.")
    return values


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate COA QR PNGs.")
    parser.add_argument("tokens", nargs="*", help="COA tokens or canonical URLs.")
    parser.add_argument("--batch", type=Path, help="Text/CSV file containing one token or URL per line.")
    parser.add_argument("--out-dir", type=Path, default=Path("."), help="Output directory.")
    parser.add_argument("--size-px", type=int, default=260, help="PNG width/height in pixels.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    try:
        try:
            import qrcode
            from PIL import Image
            from qrcode.constants import ERROR_CORRECT_M
        except ImportError as exc:
            raise CoaError(
                "Missing dependency: install with `python -m pip install -r scripts/requirements-coa.txt`.",
            ) from exc

        if args.size_px < 120:
            raise CoaError("--size-px must be at least 120.")

        args.out_dir.mkdir(parents=True, exist_ok=True)
        written: list[Path] = []

        for value in read_inputs(args):
            token, url = canonical_url(value)
            qr = qrcode.QRCode(
                version=None,
                error_correction=ERROR_CORRECT_M,
                box_size=10,
                border=4,
            )
            qr.add_data(url)
            qr.make(fit=True)
            image = qr.make_image(fill_color="black", back_color="white").convert("RGB")
            resampling = getattr(Image, "Resampling", Image).NEAREST
            image = image.resize((args.size_px, args.size_px), resampling)

            output = args.out_dir / f"{token}.png"
            if output.exists():
                raise CoaError(f"Refusing to overwrite existing QR PNG: {output}")
            image.save(output, format="PNG")
            written.append(output)

        for path in written:
            print(path)
        return 0
    except CoaError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
