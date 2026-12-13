import { Pool } from 'pg';

const globalForPg = globalThis as unknown as { pool?: Pool };
export const pool = globalForPg.pool ?? new Pool({
  connectionString: process.env.DATABASE_URL,
  max: 10,
  idleTimeoutMillis: 30_000,
  connectionTimeoutMillis: 5_000,
  ...(process.env.DATABASE_SSL === 'true' ? { ssl: { rejectUnauthorized: true } } : {})
});
if (process.env.NODE_ENV !== 'production') globalForPg.pool = pool;

export function requireDatabase() {
  if (!process.env.DATABASE_URL) throw new Error('Database is not configured');
  return pool;
}
