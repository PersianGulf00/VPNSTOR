# VPN STORE

A Persian-first, RTL storefront and order-management foundation for a VPN subscription business. It includes a responsive cyber-dark storefront, PostgreSQL-backed account/order APIs, admin order review with an audit trail, and an explicit adapter boundary for a future VPN control-panel integration.

> **Deployment truth:** This repository does not contain VPN credentials, real server inventory, a payment-provider integration, receipt upload/storage, or automatic VPN provisioning. Sample plan rows are catalog examples only. Orders are not proof of payment, and no VPN configuration is fabricated or delivered. Connect and test real providers before taking money or promising service.

## Architecture

- **Web/UI:** Next.js App Router, React, TypeScript, Tailwind CSS 4, Lucide icons. Server-rendered shell, client-side interactive RTL storefront and admin order console.
- **API:** Next.js route handlers; Zod validation; parameterized `pg` queries; bcrypt password hashing; signed, HTTP-only, SameSite session cookie (7-day expiry); customer/admin role checks.
- **Persistence:** PostgreSQL DDL in `db/schema.sql`. Order status changes use row locks and one transaction; status history is written to `order_events`; admin changes are recorded in `admin_audit_logs`.
- **Integration seam:** `src/lib/vpn-adapter.ts` defines provisioning, renewal, disable, usage and configuration methods. The default adapter always refuses operation until a real provider is configured.

### Implemented routes

| Route | Purpose |
|---|---|
| `GET /api/products` | Active catalog (database-backed) |
| `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me` | Account/session basics |
| `POST /api/orders`, `GET /api/orders` | Create and list the signed-in user's orders |
| `GET /api/admin/orders` | Admin-only order listing |
| `PATCH /api/admin/orders/:id` | Admin-only, validated status transition and audit entry |

Order states: `pending_payment`, `payment_review`, `approved`, `processing`, `delivered`, `rejected`, `cancelled`, `refunded`. A rejection requires a reason. Order creation snapshots the current server-side product name and price (never accepts a client-submitted price).

## Run locally

Requirements: Node.js 22+, npm, PostgreSQL 15+.

```bash
npm ci
cp .env.example .env.local
# Set DATABASE_URL to your local PostgreSQL database and AUTH_SECRET to a random secret.
psql "$DATABASE_URL" -f db/schema.sql
npm run dev
```

Open `http://localhost:3000`. Catalog plans and prices are seeded examples. Without PostgreSQL, the visual storefront still loads, while account, catalog API, and order actions clearly report that the backend is unavailable.

Generate a secret with `openssl rand -base64 48`. Never check `.env*` into source control.

### Create the first administrator

1. Register an account through the website.
2. Promote that account from a trusted server shell (replace the email):

```sql
UPDATE users SET role = 'admin' WHERE email = 'operator@example.com';
```

Never expose role selection in public registration. Admins can then open `/admin` and review orders. For a rejected order, enter the reason in the internal-note box before selecting **رد پرداخت** or **رد سفارش**.

## Ubuntu deployment with Docker and Nginx

### Automated first install

For a fresh Ubuntu 22.04/24.04/25.04/25.10/26.04 server, first copy/clone this project onto the server, configure DNS to point to it, then run from the repository root:

```bash
sudo SITE_DOMAIN=vpn.example.com SUPPORT_EMAIL=admin@example.com bash scripts/install-ubuntu.sh
```

Or run `sudo bash scripts/install-ubuntu.sh` and enter the domain and email when prompted. The script installs Ubuntu's Docker/Compose, Nginx and Certbot packages; generates missing secrets; preserves an existing `.env`; builds and starts the containers; requests an HTTPS certificate only for the selected `SITE_DOMAIN`; and configures the Nginx reverse proxy. It does not run a global Certbot renewal check or modify certificates for unrelated domains. It backs up an existing Nginx site of the same name and never removes Docker volumes. It aborts if the domain does not resolve, HTTPS setup fails, or Apache vhost files are present. Apache-hosted sites are not migrated automatically; set `ALLOW_APACHE_VHOST_DOWNTIME=1` only if you explicitly accept that those sites will stop working. Permit TCP 80/443 in the server firewall before running it; never open PostgreSQL's port publicly.

The installer does not register an administrator or enable a VPN provider/payment gateway. Complete the first-admin instructions below and integrate real providers before accepting orders.

### Manual install / troubleshooting

1. Point your domain's DNS `A`/`AAAA` records to the server. Permit inbound TCP 80/443 only; do not expose PostgreSQL publicly.
2. Install Docker Engine and the Compose plugin from Docker's official Ubuntu repository. Install Nginx and Certbot from Ubuntu packages.
3. Clone the repository onto the server, create the production environment file, and set unique secrets:

```bash
cp .env.example .env
printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 32)" >> .env
printf 'AUTH_SECRET=%s\n' "$(openssl rand -base64 48 | tr -d '\n')" >> .env
```

Edit `.env` and set `SITE_URL=https://vpn.example.com`, `SUPPORT_EMAIL`, and the database credentials. Preserve the generated secrets. `.env` is git-ignored.

4. Start the app and database; the schema runs on the **first** database initialization:

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f app
```

5. Obtain the first certificate before loading the supplied HTTPS server block (it references the certificate files). Temporarily configure an HTTP-only challenge vhost, then switch to the supplied TLS config:

```bash
sudo mkdir -p /var/www/html/.well-known/acme-challenge
sudo tee /etc/nginx/sites-available/vpnstore >/dev/null <<'EOF'
server {
    listen 80;
    listen [::]:80;
    server_name vpn.example.com www.vpn.example.com;
    location /.well-known/acme-challenge/ { root /var/www/html; }
    location / { return 404; }
}
EOF
sudo ln -s /etc/nginx/sites-available/vpnstore /etc/nginx/sites-enabled/vpnstore
sudo nginx -t && sudo systemctl reload nginx
sudo certbot certonly --webroot -w /var/www/html -d vpn.example.com -d www.vpn.example.com
sudo cp nginx/vpnstore.conf /etc/nginx/sites-available/vpnstore
sudo nginx -t && sudo systemctl reload nginx
```

Verify automatic renewal with `sudo certbot renew --dry-run`. The app binds to `127.0.0.1:3000`; host Nginx terminates TLS. Compose keeps PostgreSQL on an internal Docker network. Check DNS, firewall, certificate, `DATABASE_URL`, and logs if the health check fails.

### Updates and backups

```bash
git pull --ff-only
docker compose up -d --build
```

Back up PostgreSQL before schema/data changes and before every update. Example logical backup:

```bash
docker compose exec -T db pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" > "backup-$(date +%F-%H%M).sql"
```

Keep backups encrypted and off-host; test restores. The initial schema is an init-only Compose mount, so later schema changes must be applied deliberately with a reviewed migration. Do not blindly recreate the database volume.

## Security and operational work still required before a public launch

- The included rate limiter is process-local and resets on restart. Put a shared rate limiter (for example Redis), request/body limits, monitoring and abuse controls in place for multi-instance production.
- Configure backups, secret rotation, database TLS where available (`DATABASE_SSL=true`), mail delivery, account verification/password reset, privacy/retention policies and alerting.
- The basic manual payment reference field is not a receipt-upload workflow. Add private object storage, MIME/content inspection, malware scanning, signed access, retention limits and a payment review process before accepting receipt files.
- Integrate and test a real payment gateway's signed webhooks with replay protection/idempotency before confirming online payments. Never trust a browser redirect as proof of payment.
- Implement VPN provisioning through `VpnPanelAdapter`, encrypt config secrets with a managed key, add durable retryable jobs/idempotency, and verify suspend/renew/revoke behavior before enabling fulfillment.
- Tickets, wallet administration, discounts, invoices, user/product/server CRUD, analytics, manager permissions and activity reports have database foundations or UI seams only; they are not represented as completed functionality. Only the listed API routes are currently operational.
- Review CSP, proxy trust, database privilege separation, dependency advisories, penetration test results, incident response and applicable local laws with a security professional before production.

## Quality checks

```bash
npm run lint
npm run build
npm audit
```
