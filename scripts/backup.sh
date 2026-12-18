#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
CONFIG_BACKUP_DIR="$(sed -n 's/^BACKUP_DIR=//p' .env 2>/dev/null | head -n1 || true)"
DEST="${BACKUP_DIR:-${CONFIG_BACKUP_DIR:-$ROOT/backups}}"
mkdir -p "$DEST"; chmod 700 "$DEST"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
TMP="$DEST/vpnstor-$STAMP.sql.gz.tmp"
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=plain' | gzip -9 > "$TMP"
gzip -t "$TMP"
mv "$TMP" "$DEST/vpnstor-$STAMP.sql.gz"
sha256sum "$DEST/vpnstor-$STAMP.sql.gz" > "$DEST/vpnstor-$STAMP.sql.gz.sha256"
find "$DEST" -type f -name 'vpnstor-*.sql.gz' -mtime +30 -delete
find "$DEST" -type f -name 'vpnstor-*.sql.gz.sha256' -mtime +30 -delete
echo "Backup created: $DEST/vpnstor-$STAMP.sql.gz"
