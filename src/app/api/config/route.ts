import { NextResponse } from 'next/server';
export const dynamic = 'force-dynamic';
export async function GET() {
  const candidate = process.env.SUPPORT_EMAIL || 'support@example.com';
  const email = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(candidate) ? candidate : 'support@example.com';
  let siteUrl: string | null = null;
  try { const parsed = new URL(process.env.SITE_URL || ''); if (['https:', 'http:'].includes(parsed.protocol)) siteUrl = parsed.origin; } catch { /* optional deployment setting */ }
  return NextResponse.json({ supportEmail: email, siteUrl }, { headers: { 'Cache-Control': 'no-store' } });
}
