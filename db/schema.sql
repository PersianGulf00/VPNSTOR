CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE TYPE account_role AS ENUM ('customer', 'admin');
CREATE TYPE order_status AS ENUM ('pending_payment','payment_review','approved','processing','delivered','rejected','cancelled','refunded');
CREATE TABLE users (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(), name VARCHAR(80) NOT NULL,
  email VARCHAR(254) NOT NULL UNIQUE, password_hash TEXT NOT NULL,
  role account_role NOT NULL DEFAULT 'customer', wallet_irr BIGINT NOT NULL DEFAULT 0 CHECK (wallet_irr >= 0),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE products (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(), slug VARCHAR(100) NOT NULL UNIQUE,
  name VARCHAR(150) NOT NULL, description TEXT NOT NULL DEFAULT '',
  duration_days INTEGER NOT NULL CHECK (duration_days > 0),
  traffic_gb INTEGER, price_irr BIGINT NOT NULL CHECK (price_irr >= 0),
  active BOOLEAN NOT NULL DEFAULT true, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE orders (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(), user_id UUID NOT NULL REFERENCES users(id),
  product_id UUID REFERENCES products(id) ON DELETE SET NULL,
  product_name VARCHAR(150) NOT NULL, amount_irr BIGINT NOT NULL CHECK(amount_irr >= 0),
  status order_status NOT NULL DEFAULT 'pending_payment', payment_reference VARCHAR(120),
  rejection_reason TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX orders_user_created_idx ON orders(user_id, created_at DESC);
CREATE INDEX orders_status_idx ON orders(status, created_at DESC);
CREATE TABLE order_events (
  id BIGSERIAL PRIMARY KEY, order_id UUID NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
  actor_id UUID REFERENCES users(id) ON DELETE SET NULL,
  from_status order_status, to_status order_status NOT NULL, note TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE admin_audit_logs (
  id BIGSERIAL PRIMARY KEY, admin_id UUID REFERENCES users(id) ON DELETE SET NULL,
  action VARCHAR(120) NOT NULL, entity_type VARCHAR(80) NOT NULL, entity_id VARCHAR(120),
  metadata JSONB NOT NULL DEFAULT '{}', created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE payments (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(), order_id UUID NOT NULL REFERENCES orders(id),
  provider VARCHAR(40) NOT NULL, provider_reference VARCHAR(160), amount_irr BIGINT NOT NULL CHECK(amount_irr >= 0),
  status VARCHAR(24) NOT NULL CHECK(status IN ('pending','review','confirmed','rejected','refunded')),
  proof_object_key TEXT, reviewed_by UUID REFERENCES users(id), reviewed_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE subscriptions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(), user_id UUID NOT NULL REFERENCES users(id), order_id UUID NOT NULL UNIQUE REFERENCES orders(id),
  external_id VARCHAR(180), status VARCHAR(20) NOT NULL CHECK(status IN ('pending','active','expired','suspended','cancelled')),
  config_encrypted BYTEA, expires_at TIMESTAMPTZ, traffic_limit_bytes BIGINT, traffic_used_bytes BIGINT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE vpn_servers (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(), name VARCHAR(120) NOT NULL, location_code VARCHAR(20) NOT NULL,
  public_label VARCHAR(120) NOT NULL, adapter_key VARCHAR(80) NOT NULL, active BOOLEAN NOT NULL DEFAULT false,
  capacity INTEGER, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE support_tickets (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(), user_id UUID NOT NULL REFERENCES users(id), order_id UUID REFERENCES orders(id),
  subject VARCHAR(160) NOT NULL, status VARCHAR(20) NOT NULL DEFAULT 'open' CHECK(status IN ('open','waiting','answered','closed')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE ticket_messages (
  id BIGSERIAL PRIMARY KEY, ticket_id UUID NOT NULL REFERENCES support_tickets(id) ON DELETE CASCADE,
  sender_id UUID REFERENCES users(id) ON DELETE SET NULL, body TEXT NOT NULL CHECK(length(body) <= 5000),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE notifications (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(), user_id UUID NOT NULL REFERENCES users(id), title VARCHAR(160) NOT NULL,
  body TEXT NOT NULL, read_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE wallet_transactions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(), user_id UUID NOT NULL REFERENCES users(id), amount_irr BIGINT NOT NULL CHECK(amount_irr <> 0),
  kind VARCHAR(24) NOT NULL CHECK(kind IN ('credit','debit','refund','adjustment')), reference_type VARCHAR(60), reference_id UUID,
  created_by UUID REFERENCES users(id), created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- This seed is only a sample shop catalog; no server location, VPN configuration, or fulfillment is fabricated.
INSERT INTO products(id,slug,name,description,duration_days,traffic_gb,price_irr) VALUES
 ('10000000-0000-4000-8000-000000000001','starter-30','اشتراک پایه · یک ماه','قابل استفاده روی یک دستگاه · حجم پایه',30,30,890000),
 ('10000000-0000-4000-8000-000000000002','plus-180','اشتراک پلاس · شش ماه','مناسب استفاده روزمره · حجم پایه',180,180,1490000),
 ('10000000-0000-4000-8000-000000000003','pro-365','اشتراک حرفه‌ای · دوازده ماه','بیشترین صرفه‌جویی · حجم پایه',365,365,2490000);
