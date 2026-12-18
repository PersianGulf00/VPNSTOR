#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
usage(){ echo "Usage: $0 {start|stop|restart|status|logs|update|backup|restore FILE|uninstall}"; }
case "${1:-}" in
 start) docker compose up -d ;;
 stop) docker compose stop ;;
 restart) docker compose restart ;;
 status) docker compose ps; API_PORT="$(sed -n 's/^API_PORT=//p' .env | head -n1)"; curl -fsS "http://127.0.0.1:${API_PORT:-18080}/health" || true ;;
 logs) if [[ $# -ge 2 ]]; then docker compose logs -f --tail=200 "$2"; else docker compose logs -f --tail=200; fi ;;
 backup) "$ROOT/scripts/backup.sh" ;;
 restore) [[ $# == 2 ]] || { usage; exit 2; }; RESTORE_CONFIRM="${RESTORE_CONFIRM:-}" "$ROOT/scripts/restore.sh" "$2" ;;
 update)
   if [[ ! -d .git ]]; then echo "No Git checkout present; deploy a reviewed release into $ROOT first." >&2; exit 2; fi
   git pull --ff-only
   docker compose build
   docker compose run --rm migrate
   docker compose up -d --remove-orphans
   ;;
 uninstall)
   echo "This removes application containers and files but preserves Docker database volumes and backups."
   read -r -p "Type UNINSTALL to continue: " ans
   [[ "$ans" == UNINSTALL ]] || { echo "Cancelled."; exit 1; }
   docker compose down
   # Explicitly not using -v; user data is kept.
   rm -f /etc/nginx/sites-enabled/vpnstor /etc/nginx/sites-available/vpnstor /etc/cron.d/vpnstor-backup
   systemctl reload nginx || true
   echo "Containers removed; database volumes retained. Files/backups at $ROOT and /var/backups/vpnstor were kept."
   ;;
 *) usage; exit 2 ;;
esac
