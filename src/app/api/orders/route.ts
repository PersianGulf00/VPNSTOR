import { NextRequest, NextResponse } from 'next/server';
import { z } from 'zod';
import { getSession, originAllowed } from '@/lib/auth';
import { requireDatabase } from '@/lib/db';
import { apiError, clientKey, rateLimited } from '@/lib/http';
const schema = z.object({ planId: z.string().uuid(), paymentReference: z.string().trim().max(120).optional() });
export async function GET() {
  const session = await getSession(); if (!session) return apiError('برای مشاهده سفارش‌ها وارد شوید.', 401);
  try {
    const orders = await requireDatabase().query('SELECT id,product_name,amount_irr,status,payment_reference,created_at,updated_at FROM orders WHERE user_id=$1 ORDER BY created_at DESC', [session.sub]);
    return NextResponse.json({ orders: orders.rows });
  } catch (error) { console.error('orders list', error); return apiError('امکان دریافت سفارش‌ها نیست.', 503); }
}
export async function POST(request: NextRequest) {
  if (!originAllowed(request)) return apiError('درخواست نامعتبر است.', 403);
  if (rateLimited(`orders:${clientKey(request)}`, 8)) return apiError('تعداد درخواست‌ها بیش از حد است.', 429);
  const session = await getSession(); if (!session) return apiError('برای ثبت سفارش وارد شوید.', 401);
  const parsed = schema.safeParse(await request.json().catch(() => null));
  if (!parsed.success) return apiError('اطلاعات سفارش نامعتبر است.', 400);
  const db = requireDatabase();
  const client = await db.connect();
  try {
    await client.query('BEGIN');
    const product = await client.query('SELECT id,name,price_irr FROM products WHERE id=$1 AND active=true FOR SHARE', [parsed.data.planId]);
    if (!product.rowCount) { await client.query('ROLLBACK'); return apiError('این پلن در حال حاضر موجود نیست.', 404); }
    const item = product.rows[0];
    const order = await client.query(`INSERT INTO orders(user_id,product_id,product_name,amount_irr,payment_reference,status)
      VALUES($1,$2,$3,$4,$5,'pending_payment') RETURNING id,status,amount_irr,created_at`, [session.sub, item.id, item.name, item.price_irr, parsed.data.paymentReference || null]);
    await client.query('INSERT INTO order_events(order_id,actor_id,from_status,to_status,note) VALUES($1,$2,NULL,$3,$4)', [order.rows[0].id, session.sub, 'pending_payment', 'سفارش ثبت شد']);
    await client.query('COMMIT');
    return NextResponse.json({ order: order.rows[0], payment: { message: 'روش پرداخت و بررسی رسید توسط مدیر در محیط عملیاتی پیکربندی می‌شود.' } }, { status: 201 });
  } catch (error) { await client.query('ROLLBACK').catch(() => {}); console.error('create order', error); return apiError('ثبت سفارش ناموفق بود.', 503); }
  finally { client.release(); }
}
