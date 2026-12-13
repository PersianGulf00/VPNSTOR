import { NextRequest, NextResponse } from 'next/server';
import bcrypt from 'bcryptjs';
import { z } from 'zod';
import { createSession, originAllowed, setSessionCookie } from '@/lib/auth';
import { requireDatabase } from '@/lib/db';
import { apiError, clientKey, rateLimited } from '@/lib/http';

const schema = z.object({ name: z.string().trim().min(2).max(80), email: z.string().trim().email().max(254), password: z.string().min(10).max(72) });
export async function POST(request: NextRequest) {
  if (!originAllowed(request)) return apiError('درخواست نامعتبر است.', 403);
  if (rateLimited(`register:${clientKey(request)}`, 5)) return apiError('تعداد درخواست‌ها بیش از حد است.', 429);
  const parsed = schema.safeParse(await request.json().catch(() => null));
  if (!parsed.success) return apiError('نام، ایمیل معتبر و رمز حداقل ۱۰ کاراکتری وارد کنید.', 400);
  try {
    const db = requireDatabase();
    const passwordHash = await bcrypt.hash(parsed.data.password, 12);
    const result = await db.query('INSERT INTO users (name,email,password_hash) VALUES ($1,$2,$3) RETURNING id,email,role', [parsed.data.name, parsed.data.email.toLowerCase(), passwordHash]);
    const user = result.rows[0];
    const response = NextResponse.json({ user: { email: user.email, role: user.role } }, { status: 201 });
    setSessionCookie(response, await createSession({ sub: user.id, email: user.email, role: user.role }));
    return response;
  } catch (error) {
    if (typeof error === 'object' && error !== null && 'code' in error && error.code === '23505') return apiError('این ایمیل قبلاً ثبت شده است.', 409);
    console.error('register error', error);
    return apiError('سرویس حساب کاربری در دسترس نیست.', 503);
  }
}
