#!/bin/bash
# Postgres + COA backup script — run via cron or manually.
# Local backups land in ./backups; an off-site copy is pushed to Cloudflare R2
# via rclone remote "r2" (config: /root/.config/rclone/rclone.conf).
#
# Hardened 2026-06-02 (per backup audit): self-locating paths (cron-safe),
# umask 077, flock single-instance lock, atomic temp+gzip -t validation,
# sha256 sidecars, Postgres globals dump, remote prune only after upload success,
# and an optional dead-man's-switch heartbeat (HEALTHCHECK_URL).
#
# Knobs (env): R2_REMOTE="" disables off-site; COA_REQUIRED=0 makes missing COA
# non-fatal; DB_KEEP_DAYS / COA_KEEP_DAYS / R2_DB_KEEP_DAYS / R2_COA_KEEP_DAYS;
# HEALTHCHECK_URL=https://hc-ping.com/<uuid>.

set -euo pipefail
umask 077   # backups are root-only on disk

# --- self-locating: do not depend on the caller's working directory ---
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd -P)"
COMPOSE_FILE="$PROJECT_DIR/docker-compose.prod.yml"
cd "$PROJECT_DIR"

BACKUP_DIR="$PROJECT_DIR/backups"
COA_DIR="${COA_DIR:-/var/www/coa}"
COA_REQUIRED="${COA_REQUIRED:-1}"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="$BACKUP_DIR/saleor_${TIMESTAMP}.sql.gz"
GLOBALS_FILE="$BACKUP_DIR/postgres_globals_${TIMESTAMP}.sql.gz"
COA_BACKUP_FILE="$BACKUP_DIR/coa_${TIMESTAMP}.tar.gz"
DB_KEEP_DAYS="${DB_KEEP_DAYS:-14}"
COA_KEEP_DAYS="${COA_KEEP_DAYS:-365}"

# Off-site (Cloudflare R2)
R2_REMOTE="${R2_REMOTE:-r2:backup}"          # set "" to disable off-site upload
R2_DB_KEEP_DAYS="${R2_DB_KEEP_DAYS:-90}"
R2_COA_KEEP_DAYS="${R2_COA_KEEP_DAYS:-365}"
UPLOAD_FAILED=0

# Optional dead-man's-switch (e.g. healthchecks.io). No-op when unset.
HEALTHCHECK_URL="${HEALTHCHECK_URL:-}"
ping_hc() { [ -n "$HEALTHCHECK_URL" ] && curl -fsS -m 10 "${HEALTHCHECK_URL}${1:-}" >/dev/null 2>&1 || true; }
trap 'ping_hc /fail' ERR   # any unhandled failure (set -e) signals the monitor

# --- single-instance lock: never let two runs overlap ---
LOCK_FILE="/var/lock/saleor-backup.lock"
exec 9>"$LOCK_FILE"
flock -n 9 || { echo "[$(date)] Backup already running; exiting." >&2; exit 1; }

mkdir -p "$BACKUP_DIR"

# upload a file to R2; failure is recorded but does not abort the run
upload_to_r2() {  # $1 = local file, $2 = remote subdir
  [ -z "$R2_REMOTE" ] && return 0
  if rclone copy "$1" "$R2_REMOTE/$2/"; then
    echo "[$(date)] Off-site OK: $R2_REMOTE/$2/$(basename "$1")"
  else
    echo "[$(date)] WARNING: off-site upload FAILED for $1" >&2
    UPLOAD_FAILED=1
  fi
}

# write a sha256 sidecar (relative name) next to a published artifact
write_sha256() {  # $1 = published file
  ( cd "$(dirname "$1")" && sha256sum "$(basename "$1")" > "$(basename "$1").sha256" )
}

echo "[$(date)] Starting backup..."

# --- DB dump: temp -> validate -> atomic publish -> checksum -> upload ---
docker compose -f "$COMPOSE_FILE" exec -T db \
  pg_dump -U saleor -d saleor --no-owner --no-privileges \
  | gzip > "$BACKUP_FILE.tmp"
gzip -t "$BACKUP_FILE.tmp"
mv "$BACKUP_FILE.tmp" "$BACKUP_FILE"
write_sha256 "$BACKUP_FILE"
echo "[$(date)] Backup saved: $BACKUP_FILE ($(du -h "$BACKUP_FILE" | cut -f1))"
upload_to_r2 "$BACKUP_FILE" db
upload_to_r2 "$BACKUP_FILE.sha256" db

# --- Postgres globals (roles/privileges); best-effort, never fatal ---
if docker compose -f "$COMPOSE_FILE" exec -T db pg_dumpall --globals-only -U saleor 2>/dev/null \
     | gzip > "$GLOBALS_FILE.tmp" && gzip -t "$GLOBALS_FILE.tmp"; then
  mv "$GLOBALS_FILE.tmp" "$GLOBALS_FILE"
  echo "[$(date)] Globals saved: $GLOBALS_FILE"
  upload_to_r2 "$GLOBALS_FILE" postgres-globals
else
  rm -f "$GLOBALS_FILE.tmp"
  echo "[$(date)] WARNING: pg_dumpall globals failed (non-fatal)" >&2
fi

# --- COA artifacts ---
if [ ! -d "$COA_DIR" ]; then
  if [ "$COA_REQUIRED" = "1" ]; then
    echo "[$(date)] ERROR: required COA directory missing: $COA_DIR" >&2
    exit 1
  fi
  echo "[$(date)] COA directory not found, skipping (COA_REQUIRED=0): $COA_DIR"
else
  tar -C "$COA_DIR" -czf "$COA_BACKUP_FILE.tmp" .
  gzip -t "$COA_BACKUP_FILE.tmp"
  mv "$COA_BACKUP_FILE.tmp" "$COA_BACKUP_FILE"
  write_sha256 "$COA_BACKUP_FILE"
  echo "[$(date)] COA backup saved: $COA_BACKUP_FILE ($(du -h "$COA_BACKUP_FILE" | cut -f1))"
  upload_to_r2 "$COA_BACKUP_FILE" coa
  upload_to_r2 "$COA_BACKUP_FILE.sha256" coa
fi

# --- prune LOCAL backups (incl. sidecars/globals) ---
find "$BACKUP_DIR" \( -name "saleor_*.sql.gz*" -o -name "postgres_globals_*.sql.gz*" \) -mtime "+$DB_KEEP_DAYS" -delete
find "$BACKUP_DIR" -name "coa_*.tar.gz*" -mtime "+$COA_KEEP_DAYS" -delete
echo "[$(date)] Cleaned local: DB/globals >$DB_KEEP_DAYS d, COA >$COA_KEEP_DAYS d."

# --- prune OFF-SITE backups ONLY if this run's uploads all succeeded ---
if [ "$UPLOAD_FAILED" = "0" ] && [ -n "$R2_REMOTE" ]; then
  rclone delete --min-age "${R2_DB_KEEP_DAYS}d" "$R2_REMOTE/db/"              2>/dev/null || echo "[$(date)] WARNING: off-site DB prune skipped" >&2
  rclone delete --min-age "${R2_DB_KEEP_DAYS}d" "$R2_REMOTE/postgres-globals/" 2>/dev/null || true
  rclone delete --min-age "${R2_COA_KEEP_DAYS}d" "$R2_REMOTE/coa/"            2>/dev/null || echo "[$(date)] WARNING: off-site COA prune skipped" >&2
  echo "[$(date)] Off-site retention: DB ${R2_DB_KEEP_DAYS}d, COA ${R2_COA_KEEP_DAYS}d."
elif [ "$UPLOAD_FAILED" = "1" ]; then
  echo "[$(date)] Skipped off-site prune (an upload failed this run)."
fi

if [ "$UPLOAD_FAILED" = "1" ]; then
  echo "[$(date)] Completed WITH off-site upload errors."
  ping_hc /fail
  exit 1
fi

ping_hc   # success heartbeat
echo "[$(date)] Done."
