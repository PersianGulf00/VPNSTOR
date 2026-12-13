#!/usr/bin/env bash
# VPN STORE first-time deployment for Ubuntu 22.04/24.04.
# Run from the project checkout. This script does not reset database volumes or overwrite secrets.
set -Eeuo pipefail
umask 077

log() { printf '\n\033[1;34m[VPN STORE]\033[0m %s\n' "$*"; }
die() { printf '\n\033[1;31m[VPN STORE ERROR]\033[0m %s\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "ابزار $1 پیدا نشد."; }

[[ "$(id -u)" -eq 0 ]] || die "اسکریپت را با دسترسی root اجرا کنید؛ نمونه: sudo SITE_DOMAIN=vpn.example.com SUPPORT_EMAIL=you@example.com bash scripts/install-ubuntu.sh"
[[ -f /etc/os-release ]] || die "تشخیص سیستم‌عامل ممکن نیست."
# shellcheck disable=SC1091
. /etc/os-release
[[ "${ID:-}" == "ubuntu" ]] || die "این نصب‌گر فقط برای Ubuntu نوشته شده است."
case "${VERSION_ID:-}" in 22.04|24.04|25.04|25.10|26.04) ;; *) die "نسخه‌های پشتیبانی‌شده: Ubuntu 22.04، 24.04، 25.04، 25.10 یا 26.04. نسخه فعلی: ${VERSION_ID:-نامشخص}" ;; esac

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[[ -f "$ROOT_DIR/compose.yaml" && -f "$ROOT_DIR/db/schema.sql" ]] || die "فایل‌های پروژه پیدا نشدند؛ اسکریپت را از checkout کامل VPN STORE اجرا کنید."

SITE_DOMAIN="${SITE_DOMAIN:-}"
SUPPORT_EMAIL="${SUPPORT_EMAIL:-}"
if [[ -z "$SITE_DOMAIN" ]]; then read -r -p 'دامنه اصلی (مثال vpn.example.com): ' SITE_DOMAIN; fi
if [[ -z "$SUPPORT_EMAIL" ]]; then read -r -p 'ایمیل مدیر برای صدور و تمدید گواهی TLS: ' SUPPORT_EMAIL; fi
[[ "$SITE_DOMAIN" =~ ^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)(\.([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?))+$ ]] || die "نام دامنه نامعتبر است: $SITE_DOMAIN"
[[ "$SUPPORT_EMAIL" =~ ^[^[:space:]@]+@[^[:space:]@]+\.[^[:space:]@]+$ ]] || die "ایمیل معتبر برای Certbot وارد کنید."
SITE_DOMAIN="${SITE_DOMAIN,,}"

if ! getent ahosts "$SITE_DOMAIN" >/dev/null 2>&1; then
  die "دامنه $SITE_DOMAIN هنوز در DNS resolve نمی‌شود. ابتدا رکورد A/AAAA را به IP این سرور وصل کنید و سپس دوباره اجرا کنید."
fi
if [[ -d /etc/apache2/sites-enabled ]] && find /etc/apache2/sites-enabled -maxdepth 1 \( -type f -o -type l \) -name '*.conf' -print -quit | grep -q .; then
  if [[ "${ALLOW_APACHE_VHOST_DOWNTIME:-0}" != 1 ]]; then
    die "تنظیمات VirtualHost در Apache موجود است. این نصب‌گر فقط دامنه VPN STORE را در Nginx میزبانی می‌کند و سایت‌های Apache را مهاجرت نمی‌دهد. برای حفظ دامنه‌های دیگر نصب را متوقف کنید و آن‌ها را جداگانه به Nginx/Apache reverse proxy منتقل کنید؛ فقط اگر خاموش‌شدنشان را می‌پذیرید ALLOW_APACHE_VHOST_DOWNTIME=1 را صریح تنظیم کنید."
  fi
  log "تأیید صریح دریافت شد: VirtualHostهای Apache ممکن است از دسترس خارج شوند."
fi

log "نصب وابستگی‌های Ubuntu (Docker Engine، Compose، Nginx و Certbot)"
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y ca-certificates curl nginx certbot openssl python3

# Prefer Docker's official packages, rather than Ubuntu's docker.io/containerd packages.
# Mixing docker.io (containerd) with Docker's containerd.io causes the conflict seen on
# hosts that already have download.docker.com configured.
if ! grep -RqsE 'download\.docker\.com/linux/ubuntu' /etc/apt/sources.list /etc/apt/sources.list.d 2>/dev/null; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  # shellcheck disable=SC1091
  . /etc/os-release
  DOCKER_CODENAME="${UBUNTU_CODENAME:-$VERSION_CODENAME}"
  printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu %s stable\n' \
    "$(dpkg --print-architecture)" "$DOCKER_CODENAME" >/etc/apt/sources.list.d/docker.list
  apt-get update
fi

if command -v dockerd >/dev/null 2>&1; then
  # Reuse an existing daemon; add the Compose v2 plugin if it is missing.
  if ! docker compose version >/dev/null 2>&1; then apt-get install -y docker-compose-plugin; fi
else
  # Never remove an unknown container runtime automatically; it may belong to another service.
  for conflicting_package in containerd runc; do
    package_status="$(dpkg-query -W -f='${db:Status-Status}' "$conflicting_package" 2>/dev/null || true)"
    [[ "$package_status" != "installed" ]] || die "$conflicting_package از قبل نصب است و با containerd.io تداخل دارد. آن را خودکار حذف نکردم تا سرویس‌های دیگر آسیب نبینند؛ ابتدا کاربردش را بررسی کنید."
  done
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker
systemctl enable --now nginx
need docker
need openssl
docker compose version >/dev/null 2>&1 || die "Docker Compose v2 در دسترس نیست."

ENV_FILE="$ROOT_DIR/.env"
if [[ ! -f "$ENV_FILE" ]]; then
  POSTGRES_PASSWORD="$(openssl rand -hex 32)"
  AUTH_SECRET="$(openssl rand -base64 48 | tr -d '\n')"
  cat >"$ENV_FILE" <<EOF
POSTGRES_DB=vpnstore
POSTGRES_USER=vpnstore
POSTGRES_PASSWORD=$POSTGRES_PASSWORD
AUTH_SECRET=$AUTH_SECRET
SITE_URL=https://$SITE_DOMAIN
SUPPORT_EMAIL=$SUPPORT_EMAIL
EOF
  chmod 600 "$ENV_FILE"
  log "فایل .env و کلیدهای محرمانه ساخته شدند؛ مقادیر روی خروجی چاپ نمی‌شوند."
else
  chmod 600 "$ENV_FILE"
  log "فایل .env موجود حفظ شد؛ کلیدها و رمزهای آن بازنویسی نمی‌شوند."
fi

# Update public settings while preserving all existing DB and authentication secrets.
set_env_value() {
  local key="$1" value="$2"
  ENV_KEY="$key" ENV_VALUE="$value" ENV_PATH="$ENV_FILE" python3 - <<'PY'
import os, pathlib, tempfile
path = pathlib.Path(os.environ['ENV_PATH'])
key, value = os.environ['ENV_KEY'], os.environ['ENV_VALUE']
lines = path.read_text().splitlines() if path.exists() else []
out, found = [], False
for line in lines:
    if line.startswith(key + '='):
        if not found:
            out.append(f'{key}={value}')
            found = True
    else:
        out.append(line)
if not found:
    out.append(f'{key}={value}')
fd, tmp = tempfile.mkstemp(prefix='.vpnstore-env-', dir=path.parent, text=True)
try:
    with os.fdopen(fd, 'w') as f:
        f.write('\n'.join(out) + '\n')
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
finally:
    if os.path.exists(tmp): os.unlink(tmp)
PY
}
ensure_env_value() {
  local key="$1" value="$2"
  ENV_KEY="$key" ENV_VALUE="$value" ENV_PATH="$ENV_FILE" python3 - <<'PY'
import os, pathlib, tempfile
path = pathlib.Path(os.environ['ENV_PATH'])
key, value = os.environ['ENV_KEY'], os.environ['ENV_VALUE']
lines = path.read_text().splitlines() if path.exists() else []
found = any(line.startswith(key + '=') and line.split('=', 1)[1] for line in lines)
if not found:
    out, written = [], False
    for line in lines:
        if line.startswith(key + '='):
            if not written: out.append(f'{key}={value}'); written = True
        else: out.append(line)
    if not written: out.append(f'{key}={value}')
    lines = out
    fd, tmp = tempfile.mkstemp(prefix='.vpnstore-env-', dir=path.parent, text=True)
    try:
        with os.fdopen(fd, 'w') as f: f.write('\n'.join(lines) + '\n')
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
PY
}
ensure_secret() {
  local key="$1" value="$2"
  ENV_KEY="$key" ENV_VALUE="$value" ENV_PATH="$ENV_FILE" python3 - <<'PY'
import os, pathlib, tempfile
path = pathlib.Path(os.environ['ENV_PATH'])
key, replacement = os.environ['ENV_KEY'], os.environ['ENV_VALUE']
lines = path.read_text().splitlines()
values = [line.split('=', 1)[1] for line in lines if line.startswith(key + '=')]
current = values[0] if values else ''
valid = bool(current) and not current.startswith('replace-with')
if key == 'AUTH_SECRET': valid = valid and len(current) >= 32
if not valid:
    out, written = [], False
    for line in lines:
        if line.startswith(key + '='):
            if not written: out.append(f'{key}={replacement}'); written = True
        else: out.append(line)
    if not written: out.append(f'{key}={replacement}')
    fd, tmp = tempfile.mkstemp(prefix='.vpnstore-env-', dir=path.parent, text=True)
    try:
        with os.fdopen(fd, 'w') as f: f.write('\n'.join(out) + '\n')
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
PY
}
ensure_env_value POSTGRES_DB vpnstore
ensure_env_value POSTGRES_USER vpnstore
ensure_secret POSTGRES_PASSWORD "$(openssl rand -hex 32)"
ensure_secret AUTH_SECRET "$(openssl rand -base64 48 | tr -d '\n')"
set_env_value SITE_URL "https://$SITE_DOMAIN"
set_env_value SUPPORT_EMAIL "$SUPPORT_EMAIL"

log "ساخت و اجرای برنامه و PostgreSQL؛ volume موجود حذف یا reset نخواهد شد."
cd "$ROOT_DIR"
docker compose up -d --build

log "بررسی آماده‌شدن وب‌سایت"
ready=0
for attempt in $(seq 1 60); do
  if curl --silent --fail --max-time 3 http://127.0.0.1:3000/ >/dev/null; then ready=1; break; fi
  sleep 3
done
[[ "$ready" -eq 1 ]] || { docker compose logs --tail=100 app; die "برنامه روی پورت محلی 3000 آماده نشد؛ لاگ بالا را بررسی کنید."; }

NGINX_SITE=/etc/nginx/sites-available/vpnstore
NGINX_LINK=/etc/nginx/sites-enabled/vpnstore
if [[ -f "$NGINX_SITE" ]] && ! grep -q 'Managed by VPN STORE installer' "$NGINX_SITE"; then
  cp -a "$NGINX_SITE" "$NGINX_SITE.backup.$(date +%Y%m%d%H%M%S)"
  log "از تنظیم قبلی Nginx نسخه پشتیبان گرفته شد."
fi
install -d -m 755 /var/www/html/.well-known/acme-challenge /etc/nginx/sites-enabled
cat >"$NGINX_SITE" <<EOF
# Managed by VPN STORE installer. HTTP-only bootstrap for ACME validation.
server {
    listen 80;
    listen [::]:80;
    server_name $SITE_DOMAIN;
    location /.well-known/acme-challenge/ { root /var/www/html; }
    location / { return 404; }
}
EOF
ln -sfn "$NGINX_SITE" "$NGINX_LINK"
nginx -t
systemctl reload nginx

CERT_NAME="vpnstore-$SITE_DOMAIN"
log "درخواست گواهی HTTPS فقط برای $SITE_DOMAIN (نام مستقل: $CERT_NAME)"
certbot certonly --non-interactive --agree-tos --keep-until-expiring \
  --cert-name "$CERT_NAME" --email "$SUPPORT_EMAIL" --webroot -w /var/www/html -d "$SITE_DOMAIN"

TLS_TMP="$(mktemp)"
sed \
  -e "s/vpn\.example\.com/$SITE_DOMAIN/g" \
  -e "s/server_name $SITE_DOMAIN www\.$SITE_DOMAIN;/server_name $SITE_DOMAIN;/g" \
  -e "s#live/$SITE_DOMAIN/#live/$CERT_NAME/#g" \
  "$ROOT_DIR/nginx/vpnstore.conf" >"$TLS_TMP"
# Preserve installer ownership marker for safe, repeatable re-runs.
{ printf '# Managed by VPN STORE installer.\n'; cat "$TLS_TMP"; } >"$NGINX_SITE"
rm -f "$TLS_TMP"
nginx -t
systemctl reload nginx

log "بررسی گواهی HTTPS فقط برای $SITE_DOMAIN؛ گواهی دامنه‌های دیگر بررسی یا بازنویسی نمی‌شوند."
openssl x509 -in "/etc/letsencrypt/live/$CERT_NAME/fullchain.pem" -noout -checkhost "$SITE_DOMAIN"
docker compose ps

cat <<EOF

نصب VPN STORE انجام شد.
نشانی سایت: https://$SITE_DOMAIN

پیش از استفاده واقعی:
- در فایروال سرور، ورودی TCP پورت‌های 80 و 443 را مجاز کنید؛ پورت 5432 را عمومی نکنید.
- DNS دامنه باید به این سرور اشاره کند و تمدید گواهی Certbot را دوره‌ای بررسی کنید.
- پس از ثبت‌نام حساب مدیر، طبق بخش «Create the first administrator» در README.md نقش admin را به آن بدهید.
- درگاه پرداخت و پنل VPN واقعی هنوز متصل نیستند؛ سفارش یا کانفیگ نمونه به معنی سرویس تحویل‌شده نیست.
- از داده‌های PostgreSQL نسخه پشتیبان رمزگذاری‌شده و خارج از سرور تهیه کنید.

برای به‌روزرسانی بعدی: در ریشه پروژه اجرا کنید: git pull --ff-only && docker compose up -d --build
EOF
