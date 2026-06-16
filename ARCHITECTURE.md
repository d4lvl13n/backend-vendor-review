# InfinityBio Labs — platform architecture

This repository is the deployment and operations layer for the InfinityBio Labs commerce
platform: infrastructure wiring plus the operational subsystems around Saleor
(certificate-of-analysis registry, transactional email pipeline, catalog ingestion,
backup/DR, and deploy/TLS automation). The customer-facing storefront is a separate
Next.js codebase deployed on Vercel.

---

## 1. Saleor backend

The backend runs from the stock upstream image `ghcr.io/saleor/saleor:3.22` (GitHub
Container Registry); it is not forked. The GraphQL API, schema, ORM/migrations, and Celery
workers all ship inside that image.

- Upstream source: https://github.com/saleor/saleor (tag `3.22`)
- The image runs in two roles, wired by `docker-compose.prod.yml`:
  - **api** — web / GraphQL service, single endpoint at `/graphql/`
  - **worker** — Celery background worker (emails, webhooks, async jobs)
- Live on the host as `saleor-api-1` and `saleor-worker-1`.

## 2. Full-stack map

| Component | What it is | Where it lives |
|-----------|------------|----------------|
| **Saleor API + workers** | GraphQL backend, stock | `ghcr.io/saleor/saleor:3.22` image, deployed by this repo |
| **Database** | PostgreSQL 15 | `postgres:15-alpine` container + named volume |
| **Cache / Celery broker** | Valkey (Redis-compatible) | `valkey/valkey:8.1-alpine` container |
| **Dashboard** | Saleor admin + IBL branding | `infinitybio-dashboard:latest` image; branding overlay in `dashboard-branding/` |
| **Storefront** | Next.js site | Separate repo on Vercel |
| **Edge / TLS** | nginx reverse proxy + Let's Encrypt | `nginx/` + `scripts/init-ssl.sh` |
| **COA registry** | Lab certificate tokens (JSON + PDF) | Static files under `/var/www/coa`, managed by `scripts/coa-*.py` |

## 3. Configuration & secrets

The tracked `backend.env`, `common.env`, and `replica_user.sql` contain stock Saleor
template defaults (`saleor:saleor`, `SECRET_KEY=changeme`). Real production values are
injected from a gitignored `.env.prod` on the host; the expected shape is documented in
`.env.prod.example` (server, URLs, DB, channel, catalog feeds, GHCR org, affiliate secrets).

## 4. Operational subsystems

### 4.1 Certificate-of-Analysis (COA) registry — `scripts/coa_common.py` + `coa-*.py`

Publishes tamper-evident lab certificates referenced by QR codes printed once onto physical
product vials, so a token stays stable from print time through the vial lifecycle. Each
token resolves to a JSON sidecar (and usually a PDF) served as static files via nginx at
`https://api.infinitybiolabs.com/media/coa/{TOKEN}.{json,pdf}`.

- **Token design** — 12-character Crockford-like alphabet excluding ambiguous glyphs
  (`I L O U 0 1`), formatted `XXXX-XXXX-XXXX`, minted with the `secrets` CSPRNG.
- **State machine** — every record passes `validate_record()`; statuses are
  `pending → active`, plus `superseded`, `recalled`, and `shared`:
  - `pending` — reserved before the lab PDF exists so pre-printed labels resolve; cannot
    carry certificate fields until published.
  - `active` — authenticated certificate with PDF URL, SHA-256 hash, batch number, issue
    date, lab name. Supports a `pdfs[]` array (multiple lab reports per token, each hashed).
  - `superseded` / `recalled` — require a linked successor token / a recall reason.
  - `shared` — misprint fallback where many vials share one QR; backs a storefront product
    picker rather than a single certificate.
- **Integrity** — SHA-256 of each PDF is recorded and validated; writes are atomic
  (temp file + `rename`, `0644` for nginx); publish is one-way (`pending → active`) and
  refuses to clobber an already-active, superseded, or recalled record.
- **Tooling** — `coa-allocate` (mint tokens for a SKU list), `coa-reserve` (write pending
  records), `coa-publish` (publish PDF + JSON), `coa-admin` (recall / supersede),
  `coa-qr` (print-ready QR PNGs), `coa-index` (rebuild `index.json` for the shared-token
  picker).

### 4.2 Transactional email pipeline — `scripts/email_templates/`

Re-skins Saleor's 15 transactional emails (account confirmation, password reset, order
confirmation/fulfillment/refund, invoices, gift cards) to match the storefront brand.

- Authored in Handlebars (pybars3), the engine Saleor's `user_email` plugin uses, reusing
  Saleor's variables, `{{#if}}`/`{{#each}}` blocks, and the `{{price}}` / `{{format_address}}`
  helpers.
- `build_email_templates.py` is the source of truth (brand tokens → HTML in `dist/`);
  `install.sh` loads the built HTML into the plugin's `EmailTemplate` rows after backing up
  existing ones.

### 4.3 Catalog ingestion — `catalog/sync.py`

Non-destructive product importer that upserts the catalog into Saleor over GraphQL. Never
deletes — only creates or updates. Modes: full sync, `--dry-run`, `--stock-only`,
`--images`, `--seo`. Models the product taxonomy (product types, ~20 categories, curated
collections).

### 4.4 Backup & disaster recovery — `scripts/backup-db.sh`

Backs up Postgres and the COA file tree. Single-instance `flock` lock, `umask 077`,
self-locating paths, atomic writes with `gzip -t` validation, SHA-256 sidecars, and a
Postgres globals dump. Off-site replication to Cloudflare R2 via `rclone`, remote pruning
only after a verified upload, independent local/remote retention windows, and an optional
dead-man's-switch heartbeat (`HEALTHCHECK_URL`).

### 4.5 Deploy & TLS — `scripts/deploy.sh`, `scripts/init-ssl.sh`, `.github/workflows/`

- `deploy.sh` — pull + recreate, whole-stack or a single service.
- `init-ssl.sh` — first-run Let's Encrypt issuance via ACME HTTP challenge, multi-domain.
- `.github/workflows/` — CI and deploy pipelines.

### 4.6 Edge — `nginx/`

Reverse proxy fronting the API and dashboard, TLS termination with shared `ssl-params`, and
static serving of the COA registry files.

## 5. Request flow

```
                 ┌─────────────┐
  Browser ──────▶│    nginx    │  (TLS, reverse proxy, static COA files)
                 └──────┬──────┘
          ┌────────────┴────────────┐
          ▼                         ▼
   Saleor API (GraphQL)        Dashboard (admin SPA)
   ghcr.io/saleor/saleor:3.22  → GraphQL client of the same API
          │
          ├─ PostgreSQL 15        (system of record)
          └─ Valkey               (cache + Celery broker) ──▶ Saleor worker

  Storefront (Next.js on Vercel) ──▶ Saleor GraphQL API (same endpoint)
```

The storefront and dashboard are both GraphQL clients of the same Saleor API. The affiliate
program is split across Saleor (discount vouchers + an `ORDER_PAID` webhook) and
storefront-side services on Vercel; the Saleor half is configured on this host.

## 6. Repository layout

```
docker-compose.yml / .prod.yml   full stack wiring (services, volumes, env files)
nginx/                           reverse proxy + TLS config
scripts/
  coa_common.py, coa-*.py        COA registry tooling (§4.1)
  email_templates/               transactional emails (§4.2)
  backup-db.sh                   Postgres + COA backup / off-site DR (§4.4)
  deploy.sh, init-ssl.sh         deploy + TLS bootstrap (§4.5)
catalog/                         product data (CSVs + images) and sync.py (§4.3)
dashboard-branding/              assets + overlay to brand the dashboard image
.github/workflows/               CI / deploy pipelines
.env.prod.example                expected production environment shape
```
