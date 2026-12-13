import { SignJWT, jwtVerify } from 'jose';
import { cookies } from 'next/headers';
import { NextRequest, NextResponse } from 'next/server';

const COOKIE = 'vpnstore_session';
function secret() {
  const value = process.env.AUTH_SECRET;
  if (!value || value.length < 32) throw new Error('AUTH_SECRET must be at least 32 characters');
  return new TextEncoder().encode(value);
}
export type Session = { sub: string; email: string; role: 'customer' | 'admin' };
export async function createSession(user: Session) {
  return new SignJWT({ email: user.email, role: user.role }).setProtectedHeader({ alg: 'HS256' })
    .setSubject(user.sub).setIssuedAt().setExpirationTime('7d').sign(secret());
}
export async function getSession() {
  const value = (await cookies()).get(COOKIE)?.value;
  if (!value) return null;
  try {
    const { payload } = await jwtVerify(value, secret());
    if (!payload.sub || typeof payload.email !== 'string' || !['customer', 'admin'].includes(String(payload.role))) return null;
    return { sub: payload.sub, email: payload.email, role: payload.role as Session['role'] };
  } catch { return null; }
}
export function setSessionCookie(response: NextResponse, token: string) {
  response.cookies.set(COOKIE, token, { httpOnly: true, secure: process.env.NODE_ENV === 'production', sameSite: 'lax', path: '/', maxAge: 60 * 60 * 24 * 7 });
}
export function clearSessionCookie(response: NextResponse) { response.cookies.set(COOKIE, '', { httpOnly: true, secure: process.env.NODE_ENV === 'production', sameSite: 'lax', path: '/', maxAge: 0 }); }
export async function requireRole(role?: Session['role']) {
  const session = await getSession();
  if (!session || (role && session.role !== role)) return null;
  return session;
}
export function originAllowed(request: NextRequest) {
  const origin = request.headers.get('origin');
  if (!origin) return true;
  try { return new URL(origin).host === request.headers.get('host'); } catch { return false; }
}
