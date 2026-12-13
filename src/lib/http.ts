import { NextResponse } from 'next/server';
const buckets = new Map<string, { count: number; reset: number }>();
export function rateLimited(key: string, limit = 15, windowMs = 60_000) {
  const now = Date.now();
  const bucket = buckets.get(key);
  if (!bucket || bucket.reset <= now) {
    if (buckets.size >= 5_000) {
      for (const [storedKey, value] of buckets) if (value.reset <= now) buckets.delete(storedKey);
      if (buckets.size >= 5_000) { const oldest = buckets.keys().next().value; if (oldest) buckets.delete(oldest); }
    }
    buckets.set(key, { count: 1, reset: now + windowMs }); return false;
  }
  bucket.count += 1;
  return bucket.count > limit;
}
export function apiError(message: string, status: number) { return NextResponse.json({ error: message }, { status }); }
export function clientKey(request: Request) { return request.headers.get('x-real-ip')?.trim() || request.headers.get('x-forwarded-for')?.split(',').at(-1)?.trim() || 'unknown'; }
