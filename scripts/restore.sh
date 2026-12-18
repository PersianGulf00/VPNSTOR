#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
if [[ $# -ne 1 || ! -f "$1" ]]; then echo "Usage: $0 backups/file.sql.gz" >&2; exit 2; fi
if [[ "${RESTORE_CONFIRM:-}" != "YES" ]]; then echo "Restore overwrites current database. Set RESTORE_CONFIRM=YES after reviewing the archive." >&2; exit 2; fi
gzip -t "$1"
"$ROOT/scripts/backup.sh"
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"'
gzip -dc "$1" | docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1'
echo "Restore completed; restart services and verify application state."
