import { NextRequest, NextResponse } from 'next/server';
import bcrypt from 'bcryptjs';
import { z } from 'zod';
import { createSession, originAllowed, setSessionCookie } from '@/lib/auth';
import { requireDatabase } from '@/lib/db';
import { apiError, clientKey, rateLimited } from '@/lib/http';
const schema = z.object({ email: z.string().email().max(254), password: z.string().min(1).max(72) });
export async function POST(request: NextRequest) {
  if (!originAllowed(request)) return apiError('درخواست نامعتبر است.', 403);
  if (rateLimited(`login:${clientKey(request)}`, 10)) return apiError('تعداد تلاش‌ها بیش از حد است.', 429);
  const parsed = schema.safeParse(await request.json().catch(() => null));
  if (!parsed.success) return apiError('ایمیل یا رمز عبور صحیح نیست.', 400);
  try {
    const result = await requireDatabase().query('SELECT id,email,password_hash,role FROM users WHERE email=$1', [parsed.data.email.toLowerCase()]);
    const user = result.rows[0];
    if (!user || !(await bcrypt.compare(parsed.data.password, user.password_hash))) return apiError('ایمیل یا رمز عبور صحیح نیست.', 401);
    const response = NextResponse.json({ user: { email: user.email, role: user.role } });
    setSessionCookie(response, await createSession({ sub: user.id, email: user.email, role: user.role }));
    return response;
  } catch (error) { console.error('login error', error); return apiError('سرویس حساب کاربری در دسترس نیست.', 503); }
}
