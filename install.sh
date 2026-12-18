#!/usr/bin/env bash
set -Eeuo pipefail
LOG=/var/log/vpnstor-install.log
if [[ $EUID -ne 0 ]]; then echo "Run with sudo: sudo bash install.sh" >&2; exit 1; fi
if [[ ! -f /etc/os-release ]]; then echo "Ubuntu 22.04 required." >&2; exit 1; fi
. /etc/os-release
if [[ "${ID:-}" != ubuntu || "${VERSION_ID:-}" != 22.04 ]]; then echo "Expected Ubuntu 22.04; detected ${PRETTY_NAME:-unknown}. Aborting without changes." >&2; exit 1; fi
exec > >(tee -a "$LOG") 2>&1
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${VPNSTOR_ROOT:-/opt/vpnstor-shop}"
CONF="$SRC/.install.conf"
DOMAIN=""; BOT_TOKEN=""; ADMIN_IDS=""; LETSENCRYPT_EMAIL=""
if [[ -f "$CONF" ]]; then set -a; . "$CONF"; set +a; fi
# Reuse existing credentials on updates when install config omits them.
if [[ -f "$ROOT/.env" ]]; then
  [[ -z "$BOT_TOKEN" ]] && BOT_TOKEN="$(sed -n 's/^BOT_TOKEN=//p' "$ROOT/.env" | head -n1)"
  [[ -z "$ADMIN_IDS" ]] && ADMIN_IDS="$(sed -n 's/^ADMIN_IDS=//p' "$ROOT/.env" | head -n1)"
fi
# Collect Telegram credentials first; secrets are entered without terminal echo and never logged.
if [[ -t 0 ]]; then
  while [[ -z "$BOT_TOKEN" ]]; do
    read -r -s -p "Telegram Bot Token (Enter to install in preparation mode): " BOT_TOKEN; echo
    [[ -z "$BOT_TOKEN" ]] && break
    if [[ ! "$BOT_TOKEN" =~ ^[0-9]+:[A-Za-z0-9_-]{20,}$ ]]; then echo "Token format does not look valid; try again."; BOT_TOKEN=""; fi
  done
  while [[ -z "$ADMIN_IDS" ]]; do
    read -r -p "Numeric Telegram admin ID(s), comma-separated (Enter to skip): " ADMIN_IDS
    ADMIN_IDS="${ADMIN_IDS//[[:space:]]/}"
    [[ -z "$ADMIN_IDS" ]] && break
    if [[ ! "$ADMIN_IDS" =~ ^[0-9]+(,[0-9]+)*$ ]]; then echo "Use numeric Telegram IDs separated by commas."; ADMIN_IDS=""; fi
  done
fi
if [[ -n "$BOT_TOKEN" && ! "$BOT_TOKEN" =~ ^[0-9]+:[A-Za-z0-9_-]{20,}$ ]]; then echo "Invalid BOT_TOKEN format in .install.conf." >&2; exit 1; fi
ADMIN_IDS="${ADMIN_IDS//[[:space:]]/}"
if [[ -n "$ADMIN_IDS" && ! "$ADMIN_IDS" =~ ^[0-9]+(,[0-9]+)*$ ]]; then echo "ADMIN_IDS must be numeric IDs separated by commas." >&2; exit 1; fi
wait_for_apt_lock() {
  local waited=0 holders=""
  while :; do
    if command -v fuser >/dev/null 2>&1; then
      holders="$(fuser /var/lib/dpkg/lock-frontend /var/lib/dpkg/lock /var/cache/apt/archives/lock 2>/dev/null || true)"
    else
      holders="$(pgrep -x apt-get || pgrep -x dpkg || true)"
    fi
    [[ -z "$holders" ]] && return 0
    if (( waited % 30 == 0 )); then echo "APT/dpkg is busy (PID(s): ${holders//$'\\n'/ }); safely waiting; lock files will not be removed."; fi
    if (( waited >= 1800 )); then echo "Timed out waiting for package manager; no lock was removed. Rerun this installer later." >&2; return 1; fi
    sleep 5; waited=$((waited+5))
  done
}
export DEBIAN_FRONTEND=noninteractive
wait_for_apt_lock
apt-get update
apt-get upgrade -y
apt-get install -y ca-certificates curl gnupg rsync git openssl gzip cron iproute2
if ! command -v docker >/dev/null 2>&1; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor --yes -o /etc/apt/keyrings/docker.gpg
  chmod a+r /etc/apt/keyrings/docker.gpg
  ARCH="$(dpkg --print-architecture)"; CODENAME="$(. /etc/os-release && echo "$VERSION_CODENAME")"
  echo "deb [arch=$ARCH signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $CODENAME stable" > /etc/apt/sources.list.d/docker.list
  apt-get update
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
if ! docker compose version >/dev/null 2>&1; then apt-get update && apt-get install -y docker-compose-plugin; fi
systemctl enable --now docker cron
mkdir -p "$ROOT" /var/backups/vpnstor
api_free_port() {
  local candidate
  for _ in $(seq 1 100); do
    candidate="$(shuf -i 20000-45000 -n 1)"
    if [[ "$candidate" != "${API_PORT:-}" && "$candidate" != "${PG_PORT:-}" && "$candidate" != "${REDIS_PORT:-}" ]] && ! ss -H -ltn | awk '{print $4}' | grep -Eq "[:.]${candidate}$"; then echo "$candidate"; return 0; fi
  done
  echo "Could not find an unused local API port." >&2; return 1
}
# Preserve runtime config and persistent bind mounts. Docker volumes are never removed by this installer.
if [[ "$SRC" != "$ROOT" ]]; then
  rsync -a --delete --exclude='.env' --exclude='.install.conf' --exclude='.venv/' --exclude='backups/' --exclude='__pycache__/' "$SRC/" "$ROOT/"
else echo "Source is already installed at $ROOT; preserving files in place."; fi
env_set() {
  local key="$1" value="$2" line found=0 tmp
  tmp="$(mktemp "$ROOT/.env.tmp.XXXXXX")"
  chmod 600 "$tmp"
  if [[ -f "$ROOT/.env" ]]; then
    while IFS= read -r line || [[ -n "$line" ]]; do
      if [[ "$line" == "$key="* ]]; then
        if (( found == 0 )); then printf '%s=%s\n' "$key" "$value" >> "$tmp"; found=1; fi
      else printf '%s\n' "$line" >> "$tmp"; fi
    done < "$ROOT/.env"
  fi
  if (( found == 0 )); then printf '%s=%s\n' "$key" "$value" >> "$tmp"; fi
  mv "$tmp" "$ROOT/.env"
}
if [[ ! -f "$ROOT/.env" ]]; then
  cp "$ROOT/.env.example" "$ROOT/.env"
  DBPW="$(openssl rand -hex 32)"; WEB="$(openssl rand -hex 32)"; HOOK="$(openssl rand -hex 32)"; API_PORT="$(api_free_port)"; PG_PORT="$(api_free_port)"; REDIS_PORT="$(api_free_port)"
  if docker volume inspect vpnstor_postgres_data >/dev/null 2>&1; then PROJECT=vpnstor; else PROJECT="vpnstor-shop-$(openssl rand -hex 4)"; fi
  env_set COMPOSE_PROJECT_NAME "$PROJECT"
  env_set API_PORT "$API_PORT"
  env_set PG_PORT "$PG_PORT"
  env_set REDIS_PORT "$REDIS_PORT"
  env_set POSTGRES_PASSWORD "$DBPW"
  env_set DATABASE_URL "postgresql+asyncpg://vpnstor:${DBPW}@127.0.0.1:${PG_PORT}/vpnstor"
  env_set ADMIN_WEB_TOKEN "$WEB"
  env_set WEBHOOK_SECRET "$HOOK"
  env_set BACKUP_DIR /var/backups/vpnstor
  [[ -n "$BOT_TOKEN" ]] && env_set BOT_TOKEN "$BOT_TOKEN"
  [[ -n "$ADMIN_IDS" ]] && env_set ADMIN_IDS "$ADMIN_IDS"
  chmod 600 "$ROOT/.env"
else
  # Existing settings and credentials are intentionally retained on reinstall.
  chmod 600 "$ROOT/.env"
fi
# Fill only missing generated secrets; retain all populated deployment settings.
set_env_if_empty() {
  local key="$1" value="$2"
  if grep -q "^${key}=" "$ROOT/.env"; then
    local old; old="$(grep -m1 "^${key}=" "$ROOT/.env" | cut -d= -f2-)"
    if [[ -z "$old" ]]; then env_set "$key" "$value"; fi
  else env_set "$key" "$value"; fi
}
DBPW="$(grep -m1 '^POSTGRES_PASSWORD=' "$ROOT/.env" | cut -d= -f2- || true)"
if [[ -z "$DBPW" ]]; then DBPW="$(openssl rand -hex 32)"; set_env_if_empty POSTGRES_PASSWORD "$DBPW"; fi
set_env_if_empty POSTGRES_USER vpnstor
set_env_if_empty POSTGRES_DB vpnstor
set_env_if_empty ADMIN_WEB_TOKEN "$(openssl rand -hex 32)"
set_env_if_empty WEBHOOK_SECRET "$(openssl rand -hex 32)"
set_env_if_empty BACKUP_DIR /var/backups/vpnstor
set_env_if_empty COMPOSE_PROJECT_NAME vpnstor
[[ -n "$BOT_TOKEN" ]] && env_set BOT_TOKEN "$BOT_TOKEN"
[[ -n "$ADMIN_IDS" ]] && env_set ADMIN_IDS "$ADMIN_IDS"
API_PORT_CURRENT="$(grep -m1 '^API_PORT=' "$ROOT/.env" | cut -d= -f2- || true)"
if [[ -z "$API_PORT_CURRENT" ]]; then API_PORT_CURRENT="$(api_free_port)"; set_env_if_empty API_PORT "$API_PORT_CURRENT"; fi
API_PORT="$API_PORT_CURRENT"
PG_PORT_CURRENT="$(grep -m1 '^PG_PORT=' "$ROOT/.env" | cut -d= -f2- || true)"
if [[ -z "$PG_PORT_CURRENT" ]]; then PG_PORT_CURRENT="$(api_free_port)"; set_env_if_empty PG_PORT "$PG_PORT_CURRENT"; fi
PG_PORT="$PG_PORT_CURRENT"
REDIS_PORT_CURRENT="$(grep -m1 '^REDIS_PORT=' "$ROOT/.env" | cut -d= -f2- || true)"
if [[ -z "$REDIS_PORT_CURRENT" ]]; then REDIS_PORT_CURRENT="$(api_free_port)"; set_env_if_empty REDIS_PORT "$REDIS_PORT_CURRENT"; fi
REDIS_PORT="$REDIS_PORT_CURRENT"
DBURL="$(grep -m1 '^DATABASE_URL=' "$ROOT/.env" | cut -d= -f2- || true)"
if [[ -z "$DBURL" || "$DBURL" == *"change-me"* ]]; then
  env_set DATABASE_URL "postgresql+asyncpg://vpnstor:${DBPW}@127.0.0.1:${PG_PORT}/vpnstor"
fi
chmod 600 "$ROOT/.env"
# Ensure the configured database uses the generated PostgreSQL password only on first install.
cd "$ROOT"
docker compose build
docker compose up -d db redis migrate
# Wait for schema migration before starting long-running services.
for i in $(seq 1 60); do
  state="$(docker compose ps --status exited -q migrate 2>/dev/null || true)"
  [[ -n "$state" ]] && break
  sleep 2
done
docker compose up -d api bot
# Reverse proxy default denies unknown hosts; when no domain is configured keep loopback-only access.
if [[ -n "$DOMAIN" ]]; then
  HTTP_LISTENERS="$(ss -H -ltn | awk '$4 ~ /:80$/ {print}')"
  if systemctl is-active --quiet nginx || [[ -z "$HTTP_LISTENERS" ]]; then
    apt-get install -y nginx certbot python3-certbot-nginx
    systemctl enable --now nginx
    sed -e "s/__DOMAIN__/$DOMAIN/g" -e "s/__API_PORT__/$API_PORT_CURRENT/g" "$ROOT/deploy/nginx/vpnstor.conf.template" > /etc/nginx/sites-available/vpnstor
    ln -sfn /etc/nginx/sites-available/vpnstor /etc/nginx/sites-enabled/vpnstor
    nginx -t && systemctl reload nginx
  if [[ -n "$LETSENCRYPT_EMAIL" ]]; then
    certbot --nginx --non-interactive --agree-tos -m "$LETSENCRYPT_EMAIL" -d "$DOMAIN" --redirect || echo "WARNING: TLS issuance failed; HTTP proxy remains available. Check DNS/firewall then run certbot manually."
  else
    certbot --nginx --non-interactive --agree-tos --register-unsafely-without-email -d "$DOMAIN" --redirect || echo "WARNING: TLS issuance failed; HTTP proxy remains available. Check DNS/firewall then run certbot manually."
  fi
  else echo "WARNING: port 80 is already used by another service; preserving it and skipping Nginx/SSL setup. Configure your existing reverse proxy to 127.0.0.1:$API_PORT_CURRENT."; fi
fi
# Daily compressed database backup at 02:15 UTC.
cat > /etc/cron.d/vpnstor-backup <<CRON
15 2 * * * root cd $ROOT && $ROOT/scripts/backup.sh >> /var/log/vpnstor-backup.log 2>&1
CRON
chmod 644 /etc/cron.d/vpnstor-backup
# Host restart policy is configured per Compose service. Validate API only when bot token may be absent.
for i in $(seq 1 30); do if curl -fsS "http://127.0.0.1:${API_PORT_CURRENT:-18080}/health" >/dev/null; then break; fi; sleep 2; done
if curl -fsS "http://127.0.0.1:${API_PORT_CURRENT:-18080}/health" >/dev/null; then HEALTH=healthy; else HEALTH=not-ready; fi
if grep -q '^ADMIN_WEB_TOKEN=$' "$ROOT/.env"; then
  echo "ADMIN_WEB_TOKEN was not initialized (check env template); set it manually in $ROOT/.env"
else echo "Admin token stored in $ROOT/.env (root-readable only). Retrieve securely on the server."; fi
echo "Install done. API health: $HEALTH. Project: $ROOT. Bot token configured: $(grep -q '^BOT_TOKEN=.' "$ROOT/.env" && echo yes || echo no)."
if [[ -z "$BOT_TOKEN" ]]; then echo "Bot is in preparation state until BOT_TOKEN is set in $ROOT/.env; then run: cd $ROOT && docker compose up -d bot"; fi
