#!/usr/bin/env python3
"""
Non-destructive product catalog sync for InfinityBio.

Reads products.csv and optionally seo.csv + images/, upserts to Saleor via
GraphQL. Never deletes products — only creates new or updates existing.

Usage:
    python3 sync.py                    # full sync (products + variants + stock + pricing)
    python3 sync.py --dry-run          # preview changes, touch nothing
    python3 sync.py --stock-only       # update stock quantities only (fast)
    python3 sync.py --images           # upload images for products missing media
    python3 sync.py --seo              # apply seo.csv (descriptions, FAQs, refs, attributes)
    python3 sync.py --stock-only --dry-run   # combinable

Environment:
    SALEOR_URL              default: http://localhost:8000/graphql/
    SALEOR_ADMIN_EMAIL      default: admin@example.com
    SALEOR_ADMIN_PASSWORD   default: admin
    SALEOR_CHANNEL_SLUG     default: default-channel
"""

import argparse
import csv
import json
import mimetypes
import os
import random
import string
import ssl
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

SALEOR_URL = os.environ.get("SALEOR_URL", "http://localhost:8000/graphql/")
ADMIN_EMAIL = os.environ.get("SALEOR_ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.environ.get("SALEOR_ADMIN_PASSWORD", "admin")
CHANNEL_SLUG = os.environ.get("SALEOR_CHANNEL_SLUG", "default-channel")

SCRIPT_DIR = Path(__file__).parent
CSV_PATH = SCRIPT_DIR / "products.csv"
SEO_CSV_PATH = SCRIPT_DIR / "seo.csv"
IMAGES_DIR = SCRIPT_DIR / "images"

SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE

PRODUCT_TYPES = [
    "Peptide", "Peptide Blend", "Hormone",
    "Injectable", "Injectable Blend", "Supply",
]

CATEGORIES = [
    "GLP-1 Receptor Agonists", "Growth Hormone Secretagogues",
    "Growth Hormone Derivatives", "Growth Factors",
    "Cytoprotective Peptides", "Thymic Peptides",
    "Melanocortin Receptor Modulators", "Copper Peptide Complexes",
    "Mitochondrial Peptides", "Pineal Peptides", "Nootropic Peptides",
    "Antimicrobial Peptides", "Neuropeptides", "Reproductive Hormones",
    "Research Small Molecules", "Peptide Blends",
    "Reference Peptides (Miscellaneous)", "Cosmetic Injectables",
    "Metabolic Injectables", "Supplies",
]

COLLECTIONS = ["Best Sellers", "Featured Products", "Research Accessories"]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def slugify(name):
    result = []
    for ch in name.lower():
        if ch.isalnum():
            result.append(ch)
        elif ch in (" ", "_", "&"):
            result.append("-")
    return "-".join(part for part in "".join(result).split("-") if part)


def random_block_id(length=10):
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=length))


def make_description_json(text):
    if not text or not text.strip():
        return ""
    return json.dumps({
        "time": int(time.time() * 1000),
        "blocks": [{"id": random_block_id(), "data": {"text": text.strip()}, "type": "paragraph"}],
        "version": "2.22.2",
    })


def make_rich_description(p1, p2, p3):
    blocks = []
    for text in [p1, p2, p3]:
        if text and text.strip():
            blocks.append({"id": random_block_id(), "data": {"text": text.strip()}, "type": "paragraph"})
    if not blocks:
        return ""
    return json.dumps({"time": int(time.time() * 1000), "blocks": blocks, "version": "2.22.2"})


# ---------------------------------------------------------------------------
# GraphQL client (stdlib-only, reused from import_products.py)
# ---------------------------------------------------------------------------

class SaleorClient:
    def __init__(self, url):
        self.url = url
        self.token = None
        self.token_time = 0
        self.refresh_token = None

    def authenticate(self):
        env_token = os.environ.get("SALEOR_AUTH_TOKEN")
        if env_token:
            self.token = env_token
            self.token_time = time.time()
            return
        result = self._raw_execute(
            'mutation($e:String!,$p:String!){tokenCreate(email:$e,password:$p){token refreshToken errors{field message}}}',
            {"e": ADMIN_EMAIL, "p": ADMIN_PASSWORD},
        )
        data = result.get("tokenCreate", {})
        if data.get("errors"):
            raise SystemExit(f"Auth failed: {data['errors']}")
        self.token = data["token"]
        self.refresh_token = data.get("refreshToken")
        self.token_time = time.time()

    def ensure_auth(self):
        if not self.token or (time.time() - self.token_time) > 240:
            if self.refresh_token:
                result = self._raw_execute(
                    'mutation($t:String!){tokenRefresh(refreshToken:$t){token errors{field message}}}',
                    {"t": self.refresh_token},
                )
                data = result.get("tokenRefresh", {})
                if not data.get("errors") and data.get("token"):
                    self.token = data["token"]
                    self.token_time = time.time()
                    return
            self.authenticate()

    def execute(self, query, variables=None):
        self.ensure_auth()
        return self._raw_execute(query, variables)

    def _raw_execute(self, query, variables=None):
        payload = json.dumps({"query": query, "variables": variables or {}}).encode()
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(self.url, data=payload, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, context=SSL_CTX, timeout=60) as resp:
                result = json.loads(resp.read())
                if "errors" in result:
                    print(f"  [GQL ERROR] {result['errors']}", file=sys.stderr)
                return result.get("data", {})
        except urllib.error.HTTPError as e:
            body = e.read().decode()[:500] if e.fp else ""
            print(f"  [HTTP {e.code}] {body}", file=sys.stderr)
            return {}
        except Exception as e:
            print(f"  [ERROR] {e}", file=sys.stderr)
            return {}

    def multipart_upload(self, product_id, image_path):
        self.ensure_auth()
        boundary = f"----FormBoundary{uuid.uuid4().hex}"
        operations = json.dumps({
            "query": """
                mutation($product:ID!,$image:Upload!,$alt:String){
                    productMediaCreate(input:{product:$product,image:$image,alt:$alt}){
                        media{id url} errors{field message}
                    }
                }
            """,
            "variables": {"product": product_id, "image": None, "alt": Path(image_path).stem.replace("-", " ").title()},
        })
        with open(image_path, "rb") as f:
            image_data = f.read()
        filename = Path(image_path).name
        content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        parts = []
        parts.append(f"--{boundary}\r\n".encode())
        parts.append(b'Content-Disposition: form-data; name="operations"\r\n\r\n')
        parts.append(operations.encode() + b"\r\n")
        parts.append(f"--{boundary}\r\n".encode())
        parts.append(b'Content-Disposition: form-data; name="map"\r\n\r\n')
        parts.append(json.dumps({"0": ["variables.image"]}).encode() + b"\r\n")
        parts.append(f"--{boundary}\r\n".encode())
        parts.append(f'Content-Disposition: form-data; name="0"; filename="{filename}"\r\n'.encode())
        parts.append(f"Content-Type: {content_type}\r\n\r\n".encode())
        parts.append(image_data + b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode())
        body = b"".join(parts)
        headers = {
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Authorization": f"Bearer {self.token}",
        }
        req = urllib.request.Request(self.url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, context=SSL_CTX, timeout=120) as resp:
                result = json.loads(resp.read())
                data = result.get("data", {}).get("productMediaCreate", {})
                errs = data.get("errors", [])
                if errs:
                    return False, errs
                return True, data.get("media", {})
        except Exception as e:
            return False, str(e)


# ---------------------------------------------------------------------------
# Fetch existing Saleor state
# ---------------------------------------------------------------------------

def fetch_existing_products(client):
    """Fetch all products with variants, stock, media. Returns dict: slug -> product_data."""
    products = {}
    cursor = None
    while True:
        after = f', after: "{cursor}"' if cursor else ""
        result = client.execute(f"""
            query {{
                products(first: 50{after}, channel: "{CHANNEL_SLUG}") {{
                    edges {{
                        node {{
                            id slug name
                            category {{ id slug }}
                            productType {{ id slug }}
                            metadata {{ key value }}
                            media {{ id }}
                            variants {{
                                id sku name
                                stocks {{ id warehouse {{ id }} quantity quantityAllocated }}
                                channelListings {{ id channel {{ slug }} price {{ amount }} costPrice {{ amount }} }}
                            }}
                        }}
                        cursor
                    }}
                    pageInfo {{ hasNextPage }}
                }}
            }}
        """)
        edges = result.get("products", {}).get("edges", [])
        for edge in edges:
            node = edge["node"]
            products[node["slug"]] = node
            cursor = edge["cursor"]
        if not result.get("products", {}).get("pageInfo", {}).get("hasNextPage"):
            break
    return products


def fetch_id_maps(client):
    """Fetch product type / category / collection / warehouse / channel IDs."""

    def paginate(query_tpl, key):
        items = {}
        cursor = None
        while True:
            after = f', after: "{cursor}"' if cursor else ""
            result = client.execute(query_tpl.format(after=after))
            edges = result.get(key, {}).get("edges", [])
            for edge in edges:
                node = edge["node"]
                items[node.get("slug") or slugify(node["name"])] = node["id"]
                cursor = edge["cursor"]
            if not result.get(key, {}).get("pageInfo", {}).get("hasNextPage"):
                break
        return items

    pt_map = paginate('query{{ productTypes(first:100{after}){{ edges{{ node{{id name slug}} cursor }} pageInfo{{hasNextPage}} }} }}', "productTypes")
    cat_map = paginate('query{{ categories(first:100{after}){{ edges{{ node{{id name slug}} cursor }} pageInfo{{hasNextPage}} }} }}', "categories")
    col_map = paginate('query{{ collections(first:100{after}, channel:"' + CHANNEL_SLUG + '"){{ edges{{ node{{id name slug}} cursor }} pageInfo{{hasNextPage}} }} }}', "collections")

    # Channel ID
    channels = client.execute('query{ channels{ id slug } }').get("channels", [])
    channel_id = next((c["id"] for c in channels if c["slug"] == CHANNEL_SLUG), None)

    # Warehouse ID
    wh_result = client.execute('query{ warehouses(first:1){ edges{ node{ id name } } } }')
    wh_edges = wh_result.get("warehouses", {}).get("edges", [])
    warehouse_id = wh_edges[0]["node"]["id"] if wh_edges else None

    return pt_map, cat_map, col_map, channel_id, warehouse_id


# ---------------------------------------------------------------------------
# CSV reading
# ---------------------------------------------------------------------------

def read_catalog_csv():
    """Read products.csv, group rows by product_name. Returns list of product dicts."""
    products = {}
    order = []
    with open(CSV_PATH, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            name = row["product_name"]
            if name not in products:
                products[name] = {
                    "product_name": name,
                    "product_slug": row.get("product_slug") or slugify(name),
                    "product_type": row["product_type"],
                    "category": row["category"],
                    "description": row.get("description", ""),
                    "seo_title": row.get("seo_title", ""),
                    "seo_description": row.get("seo_description", ""),
                    "image_filename": row.get("image_filename", ""),
                    "collection": row.get("collection", ""),
                    "is_published": row.get("is_published", "true").lower() == "true",
                    "variants": [],
                }
                order.append(name)
            products[name]["variants"].append({
                "variant_name": row["variant_name"],
                "sku": row["sku"],
                "price_usd": row["price_usd"],
                "cost_price_usd": row.get("cost_price_usd", ""),
                "stock_quantity": int(row.get("stock_quantity", 0)),
                "weight_kg": row.get("weight_kg", ""),
            })
    return [products[n] for n in order]


def read_seo_csv():
    """Read seo.csv. Returns dict: product_slug -> seo_data."""
    if not SEO_CSV_PATH.exists():
        return {}
    seo = {}
    with open(SEO_CSV_PATH, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            seo[row["product_slug"]] = row
    return seo


# ---------------------------------------------------------------------------
# Sync: full upsert
# ---------------------------------------------------------------------------

def sync_full(client, catalog, existing, pt_map, cat_map, col_map, channel_id, warehouse_id, dry_run):
    print(f"\n{'=' * 60}")
    print(f"FULL SYNC {'(DRY RUN)' if dry_run else ''}")
    print(f"{'=' * 60}")

    created, updated, skipped = 0, 0, 0

    for i, p in enumerate(catalog, 1):
        slug = p["product_slug"]
        name = p["product_name"]
        ex = existing.get(slug)

        if ex:
            changes = diff_product(p, ex, cat_map, channel_id)
            if not changes:
                print(f"  [{i}/{len(catalog)}] {name} — no changes")
                skipped += 1
                continue

            print(f"  [{i}/{len(catalog)}] {name} — UPDATE: {', '.join(changes)}")
            if not dry_run:
                update_product(client, p, ex, cat_map, col_map, channel_id, warehouse_id)
            updated += 1
        else:
            print(f"  [{i}/{len(catalog)}] {name} — CREATE ({len(p['variants'])} variants)")
            if not dry_run:
                create_product(client, p, pt_map, cat_map, col_map, channel_id, warehouse_id)
            created += 1

    print(f"\n  Summary: {created} created, {updated} updated, {skipped} unchanged")


def diff_product(csv_data, existing, cat_map, channel_id):
    """Compare CSV data against existing Saleor product. Returns list of change descriptions."""
    changes = []

    csv_cat_slug = slugify(csv_data["category"])
    ex_cat_slug = (existing.get("category") or {}).get("slug", "")
    if csv_cat_slug != ex_cat_slug:
        changes.append(f"category {ex_cat_slug}→{csv_cat_slug}")

    for cv in csv_data["variants"]:
        ex_variant = next((v for v in existing.get("variants", []) if v["sku"] == cv["sku"]), None)
        if not ex_variant:
            changes.append(f"new variant {cv['sku']}")
            continue

        ex_stock = sum(s["quantity"] for s in ex_variant.get("stocks", []))
        if int(cv["stock_quantity"]) != ex_stock:
            changes.append(f"stock {cv['sku']}: {ex_stock}→{cv['stock_quantity']}")

        ex_listing = next((l for l in ex_variant.get("channelListings", []) if l["channel"]["slug"] == CHANNEL_SLUG), None)
        if ex_listing:
            ex_price = float(ex_listing["price"]["amount"])
            csv_price = float(cv["price_usd"])
            if abs(csv_price - ex_price) > 0.009:
                changes.append(f"price {cv['sku']}: {ex_price}→{csv_price}")

    return changes


def update_product(client, csv_data, existing, cat_map, col_map, channel_id, warehouse_id):
    """Update an existing product: product-level data + variant stock/pricing."""
    product_id = existing["id"]
    slug = csv_data["product_slug"]

    product_input = {}
    desc = make_description_json(csv_data["description"])
    if desc:
        product_input["description"] = desc

    cat_id = cat_map.get(slugify(csv_data["category"]))
    if cat_id:
        product_input["category"] = cat_id

    seo_title = csv_data.get("seo_title", "").strip()
    seo_desc = csv_data.get("seo_description", "").strip()
    if seo_title or seo_desc:
        product_input["seo"] = {}
        if seo_title:
            product_input["seo"]["title"] = seo_title
        if seo_desc:
            product_input["seo"]["description"] = seo_desc

    if product_input:
        client.execute(
            'mutation($id:ID!,$input:ProductInput!){productUpdate(id:$id,input:$input){errors{field message}}}',
            {"id": product_id, "input": product_input},
        )

    variant_updates = []
    new_variants = []

    for cv in csv_data["variants"]:
        ex_variant = next((v for v in existing.get("variants", []) if v["sku"] == cv["sku"]), None)

        if ex_variant:
            update = {"id": ex_variant["id"], "sku": cv["sku"], "name": cv["variant_name"]}
            stock_updates = [{"stock": s["id"], "quantity": int(cv["stock_quantity"])}
                             for s in ex_variant.get("stocks", []) if s.get("id")]
            if stock_updates:
                update["stocks"] = {"update": stock_updates}
            else:
                update["stocks"] = {"create": [{"warehouse": warehouse_id, "quantity": int(cv["stock_quantity"])}]}

            ex_listing = next((l for l in ex_variant.get("channelListings", [])
                              if l["channel"]["slug"] == CHANNEL_SLUG and l.get("id")), None)
            if ex_listing:
                listing_input = {"channelListing": ex_listing["id"], "price": cv["price_usd"]}
                if cv.get("cost_price_usd"):
                    listing_input["costPrice"] = cv["cost_price_usd"]
                update["channelListings"] = {"update": [listing_input]}
            else:
                create_input = {"channelId": channel_id, "price": cv["price_usd"]}
                if cv.get("cost_price_usd"):
                    create_input["costPrice"] = cv["cost_price_usd"]
                update["channelListings"] = {"create": [create_input]}

            variant_updates.append(update)
        else:
            new_variants.append(cv)

    if variant_updates:
        client.execute(
            'mutation($product:ID!,$variants:[ProductVariantBulkUpdateInput!]!){productVariantBulkUpdate(product:$product,variants:$variants){errors{field message index}}}',
            {"product": product_id, "variants": variant_updates},
        )

    if new_variants:
        inputs = []
        for cv in new_variants:
            vi = {
                "name": cv["variant_name"], "sku": cv["sku"], "attributes": [],
                "channelListings": [{"channelId": channel_id, "price": cv["price_usd"],
                                     **({"costPrice": cv["cost_price_usd"]} if cv.get("cost_price_usd") else {})}],
                "stocks": [{"warehouse": warehouse_id, "quantity": int(cv["stock_quantity"])}],
            }
            if cv.get("weight_kg"):
                try:
                    vi["weight"] = float(cv["weight_kg"])
                except (ValueError, TypeError):
                    pass
            inputs.append(vi)
        client.execute(
            'mutation($id:ID!,$inputs:[ProductVariantBulkCreateInput!]!){productVariantBulkCreate(product:$id,variants:$inputs){errors{field message index}}}',
            {"id": product_id, "inputs": inputs},
        )

    col_name = csv_data.get("collection", "")
    col_id = col_map.get(slugify(col_name)) if col_name else None
    if col_id:
        client.execute(
            'mutation($id:ID!,$products:[ID!]!){collectionAddProducts(collectionId:$id,products:$products){errors{field message}}}',
            {"id": col_id, "products": [product_id]},
        )


def create_product(client, csv_data, pt_map, cat_map, col_map, channel_id, warehouse_id):
    """Create a new product with variants, stock, pricing, and channel listing."""
    name = csv_data["product_name"]
    slug = csv_data["product_slug"]
    desc = make_description_json(csv_data["description"])

    pt_id = pt_map.get(slugify(csv_data["product_type"]))
    cat_id = cat_map.get(slugify(csv_data["category"]))
    if not pt_id or not cat_id:
        print(f"    SKIP: missing product_type or category for '{name}'")
        return

    product_input = {"name": name, "slug": slug, "productType": pt_id, "category": cat_id}
    if desc:
        product_input["description"] = desc

    seo_title = csv_data.get("seo_title", "").strip()
    seo_desc = csv_data.get("seo_description", "").strip()
    if seo_title or seo_desc:
        product_input["seo"] = {}
        if seo_title:
            product_input["seo"]["title"] = seo_title
        if seo_desc:
            product_input["seo"]["description"] = seo_desc

    result = client.execute(
        'mutation($input:ProductCreateInput!){productCreate(input:$input){product{id} errors{field message}}}',
        {"input": product_input},
    )
    data = result.get("productCreate", {})
    if data.get("errors"):
        print(f"    FAILED: {data['errors']}")
        return
    product_id = data.get("product", {}).get("id")
    if not product_id:
        print(f"    FAILED: no product ID returned")
        return

    client.execute(
        'mutation($id:ID!,$input:ProductChannelListingUpdateInput!){productChannelListingUpdate(id:$id,input:$input){errors{field message}}}',
        {"id": product_id, "input": {"updateChannels": [{"channelId": channel_id, "isPublished": csv_data["is_published"], "isAvailableForPurchase": True, "visibleInListings": True}]}},
    )

    variant_inputs = []
    for cv in csv_data["variants"]:
        vi = {
            "name": cv["variant_name"], "sku": cv["sku"], "attributes": [],
            "channelListings": [{"channelId": channel_id, "price": cv["price_usd"],
                                 **({"costPrice": cv["cost_price_usd"]} if cv.get("cost_price_usd") else {})}],
            "stocks": [{"warehouse": warehouse_id, "quantity": int(cv["stock_quantity"])}],
        }
        if cv.get("weight_kg"):
            try:
                vi["weight"] = float(cv["weight_kg"])
            except (ValueError, TypeError):
                pass
        variant_inputs.append(vi)

    client.execute(
        'mutation($id:ID!,$inputs:[ProductVariantBulkCreateInput!]!){productVariantBulkCreate(product:$id,variants:$inputs){errors{field message index}}}',
        {"id": product_id, "inputs": variant_inputs},
    )

    col_name = csv_data.get("collection", "")
    col_id = col_map.get(slugify(col_name)) if col_name else None
    if col_id:
        client.execute(
            'mutation($id:ID!,$products:[ID!]!){collectionAddProducts(collectionId:$id,products:$products){errors{field message}}}',
            {"id": col_id, "products": [product_id]},
        )


# ---------------------------------------------------------------------------
# Sync: stock only
# ---------------------------------------------------------------------------

def sync_stock(client, catalog, existing, warehouse_id, dry_run):
    print(f"\n{'=' * 60}")
    print(f"STOCK SYNC {'(DRY RUN)' if dry_run else ''}")
    print(f"{'=' * 60}")

    updated, skipped = 0, 0

    for p in catalog:
        slug = p["product_slug"]
        ex = existing.get(slug)
        if not ex:
            print(f"  {p['product_name']} — not in Saleor, skip (use full sync to create)")
            skipped += 1
            continue

        for cv in p["variants"]:
            ex_variant = next((v for v in ex.get("variants", []) if v["sku"] == cv["sku"]), None)
            if not ex_variant:
                print(f"  {cv['sku']} — variant not found, skip")
                skipped += 1
                continue

            current_stock = sum(s["quantity"] for s in ex_variant.get("stocks", []))
            new_stock = int(cv["stock_quantity"])
            if current_stock == new_stock:
                continue

            print(f"  {cv['sku']:<10} {p['product_name']:<40} {current_stock} → {new_stock}")
            if not dry_run:
                client.execute(
                    'mutation($sku:String!,$stocks:[StockInput!]!){productVariantStocksUpdate(sku:$sku,stocks:$stocks){errors{field message}}}',
                    {"sku": cv["sku"], "stocks": [{"warehouse": warehouse_id, "quantity": new_stock}]},
                )
            updated += 1

    print(f"\n  Summary: {updated} stock updates{' (dry run)' if dry_run else ''}, {skipped} skipped")


# ---------------------------------------------------------------------------
# Sync: images
# ---------------------------------------------------------------------------

def sync_images(client, catalog, existing, dry_run):
    print(f"\n{'=' * 60}")
    print(f"IMAGE SYNC {'(DRY RUN)' if dry_run else ''}")
    print(f"{'=' * 60}")

    uploaded, skipped = 0, 0

    for p in catalog:
        slug = p["product_slug"]
        filename = p.get("image_filename", "")
        if not filename:
            continue

        ex = existing.get(slug)
        if not ex:
            print(f"  {slug} — not in Saleor, skip")
            skipped += 1
            continue

        if ex.get("media"):
            skipped += 1
            continue

        image_path = IMAGES_DIR / filename
        if not image_path.exists():
            print(f"  {slug} — image file '{filename}' not found in {IMAGES_DIR}")
            skipped += 1
            continue

        size_kb = image_path.stat().st_size // 1024
        print(f"  {slug} — uploading {filename} ({size_kb}KB)")
        if not dry_run:
            ok, result = client.multipart_upload(ex["id"], str(image_path))
            if ok:
                print(f"    OK: {result.get('url', '')[:80]}")
            else:
                print(f"    FAILED: {result}")
        uploaded += 1

    print(f"\n  Summary: {uploaded} uploaded{' (dry run)' if dry_run else ''}, {skipped} skipped (already have media or not found)")


# ---------------------------------------------------------------------------
# Sync: SEO enrichment
# ---------------------------------------------------------------------------

def sync_seo(client, existing, dry_run):
    print(f"\n{'=' * 60}")
    print(f"SEO SYNC {'(DRY RUN)' if dry_run else ''}")
    print(f"{'=' * 60}")

    seo_data = read_seo_csv()
    if not seo_data:
        print("  No seo.csv found or empty. Nothing to do.")
        return

    updated, skipped = 0, 0

    for slug, row in seo_data.items():
        ex = existing.get(slug)
        if not ex:
            print(f"  {slug} — not in Saleor, skip")
            skipped += 1
            continue

        product_id = ex["id"]
        changes = []

        product_input = {}
        desc = make_rich_description(row.get("description_p1", ""), row.get("description_p2", ""), row.get("description_p3", ""))
        if desc:
            product_input["description"] = desc
            changes.append("description")

        seo_title = row.get("seo_title", "").strip()
        seo_desc = row.get("seo_description", "").strip()
        if seo_title or seo_desc:
            product_input["seo"] = {}
            if seo_title:
                product_input["seo"]["title"] = seo_title
            if seo_desc:
                product_input["seo"]["description"] = seo_desc
            changes.append("seo")

        metadata = []
        for key in ["purity", "form", "storage", "molecular_weight", "cas_number", "sequence",
                     "origin", "solubility", "research_category"]:
            val = row.get(key, "").strip()
            if val:
                metadata.append({"key": key, "value": val})

        for n in range(1, 6):
            q = row.get(f"faq_{n}_q", "").strip()
            a = row.get(f"faq_{n}_a", "").strip()
            if q:
                metadata.append({"key": f"faq_{n}_q", "value": q})
            if a:
                metadata.append({"key": f"faq_{n}_a", "value": a})

        for n in range(1, 4):
            ref = row.get(f"ref_{n}", "").strip()
            if ref:
                metadata.append({"key": f"ref_{n}", "value": ref})

        if metadata:
            changes.append(f"{len(metadata)} metadata keys")

        if not changes:
            skipped += 1
            continue

        print(f"  {slug} — {', '.join(changes)}")
        if not dry_run:
            if product_input:
                client.execute(
                    'mutation($id:ID!,$input:ProductInput!){productUpdate(id:$id,input:$input){errors{field message}}}',
                    {"id": product_id, "input": product_input},
                )
            if metadata:
                client.execute(
                    'mutation($id:ID!,$input:[MetadataInput!]!){updateMetadata(id:$id,input:$input){errors{field message}}}',
                    {"id": product_id, "input": metadata},
                )
        updated += 1

    print(f"\n  Summary: {updated} enriched{' (dry run)' if dry_run else ''}, {skipped} skipped")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Non-destructive Saleor product catalog sync")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without applying")
    parser.add_argument("--stock-only", action="store_true", help="Only update stock quantities")
    parser.add_argument("--images", action="store_true", help="Upload images for products without media")
    parser.add_argument("--seo", action="store_true", help="Apply seo.csv (descriptions, FAQs, refs)")
    args = parser.parse_args()

    no_mode = not (args.stock_only or args.images or args.seo)

    print(f"{'=' * 60}")
    print(f"InfinityBio Catalog Sync {'(DRY RUN)' if args.dry_run else ''}")
    print(f"{'=' * 60}")
    print(f"  API:       {SALEOR_URL}")
    print(f"  Channel:   {CHANNEL_SLUG}")
    print(f"  CSV:       {CSV_PATH}")
    if args.seo:
        print(f"  SEO CSV:   {SEO_CSV_PATH}")
    if args.images:
        print(f"  Images:    {IMAGES_DIR}")
    print(f"  Mode:      {'full' if no_mode else ' + '.join(f for f in ['stock-only', 'images', 'seo'] if getattr(args, f.replace('-', '_')))}")

    client = SaleorClient(SALEOR_URL)
    client.authenticate()
    print("  Auth:      OK\n")

    catalog = read_catalog_csv()
    print(f"  CSV loaded: {len(catalog)} products, {sum(len(p['variants']) for p in catalog)} variants")

    pt_map, cat_map, col_map, channel_id, warehouse_id = fetch_id_maps(client)
    print(f"  Saleor:    {len(pt_map)} product types, {len(cat_map)} categories, {len(col_map)} collections")

    if not channel_id:
        raise SystemExit(f"Channel '{CHANNEL_SLUG}' not found")
    if not warehouse_id:
        raise SystemExit("No warehouse found")

    existing = fetch_existing_products(client)
    print(f"  Existing:  {len(existing)} products in Saleor")

    if no_mode:
        sync_full(client, catalog, existing, pt_map, cat_map, col_map, channel_id, warehouse_id, args.dry_run)

    if args.stock_only:
        sync_stock(client, catalog, existing, warehouse_id, args.dry_run)

    if args.images:
        sync_images(client, catalog, existing, args.dry_run)

    if args.seo:
        sync_seo(client, existing, args.dry_run)

    print(f"\n{'=' * 60}")
    print("Done.")
    print(f"{'=' * 60}")


if __name__ == "__main__":
    main()
