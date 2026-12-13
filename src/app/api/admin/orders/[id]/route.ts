import { NextRequest, NextResponse } from 'next/server';
import { z } from 'zod';
import { originAllowed, requireRole } from '@/lib/auth';
import { requireDatabase } from '@/lib/db';
import { apiError } from '@/lib/http';
const schema = z.object({ status: z.enum(['payment_review','approved','processing','delivered','rejected','cancelled','refunded']), note: z.string().trim().max(500).optional() }).refine((value) => value.status !== 'rejected' || Boolean(value.note), { message: 'برای رد سفارش، ثبت دلیل الزامی است.' });
const allowed: Record<string, string[]> = {
  pending_payment: ['payment_review','cancelled'], payment_review: ['approved','rejected','cancelled'], approved: ['processing','cancelled','refunded'],
  processing: ['delivered','rejected','cancelled'], delivered: ['refunded'], rejected: ['refunded'], cancelled: [], refunded: []
};
export async function PATCH(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  if (!originAllowed(request)) return apiError('درخواست نامعتبر است.', 403);
  const admin = await requireRole('admin'); if (!admin) return apiError('دسترسی مدیر لازم است.', 403);
  const parsed = schema.safeParse(await request.json().catch(() => null)); if (!parsed.success) return apiError('وضعیت یا یادداشت نامعتبر است.', 400);
  const { id } = await params; const db = requireDatabase(); const client = await db.connect();
  try {
    await client.query('BEGIN');
    const found = await client.query('SELECT status FROM orders WHERE id=$1 FOR UPDATE', [id]);
    if (!found.rowCount) { await client.query('ROLLBACK'); return apiError('سفارش پیدا نشد.', 404); }
    const previous = found.rows[0].status;
    if (!allowed[previous]?.includes(parsed.data.status)) { await client.query('ROLLBACK'); return apiError('این تغییر وضعیت مجاز نیست.', 409); }
    const updated = await client.query('UPDATE orders SET status=$1,rejection_reason=$2,updated_at=now() WHERE id=$3 RETURNING id,status,updated_at', [parsed.data.status, parsed.data.status === 'rejected' ? parsed.data.note : null, id]);
    await client.query('INSERT INTO order_events(order_id,actor_id,from_status,to_status,note) VALUES($1,$2,$3,$4,$5)', [id, admin.sub, previous, parsed.data.status, parsed.data.note || null]);
    await client.query('INSERT INTO admin_audit_logs(admin_id,action,entity_type,entity_id,metadata) VALUES($1,$2,$3,$4,$5)', [admin.sub, 'order.status_changed', 'order', id, JSON.stringify({ from: previous, to: parsed.data.status })]);
    await client.query('COMMIT'); return NextResponse.json({ order: updated.rows[0] });
  } catch (error) { await client.query('ROLLBACK').catch(() => {}); console.error('order update', error); return apiError('به‌روزرسانی سفارش ناموفق بود.', 503); }
  finally { client.release(); }
}
