import { NextRequest, NextResponse } from 'next/server';
import { clearSessionCookie, originAllowed } from '@/lib/auth';
import { apiError } from '@/lib/http';
export async function POST(request: NextRequest) {
  if (!originAllowed(request)) return apiError('درخواست نامعتبر است.', 403);
  const response = NextResponse.json({ ok: true }); clearSessionCookie(response); return response;
}
