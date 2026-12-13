import { NextResponse } from 'next/server';
import { requireRole } from '@/lib/auth';
import { requireDatabase } from '@/lib/db';
import { apiError } from '@/lib/http';
export async function GET() {
  const admin = await requireRole('admin'); if (!admin) return apiError('دسترسی مدیر لازم است.', 403);
  try {
    const result = await requireDatabase().query(`SELECT o.id,o.product_name,o.amount_irr,o.status,o.payment_reference,o.created_at,u.name AS customer_name,u.email AS customer_email
      FROM orders o JOIN users u ON u.id=o.user_id ORDER BY o.created_at DESC LIMIT 200`);
    return NextResponse.json({ orders: result.rows });
  } catch (error) { console.error('admin orders', error); return apiError('امکان دریافت سفارش‌ها نیست.', 503); }
}
