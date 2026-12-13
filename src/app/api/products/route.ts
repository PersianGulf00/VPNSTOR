import { NextResponse } from 'next/server';
import { requireDatabase } from '@/lib/db';
export async function GET() {
  try {
    const result = await requireDatabase().query('SELECT id,slug,name,description,duration_days,traffic_gb,price_irr FROM products WHERE active=true ORDER BY price_irr ASC');
    return NextResponse.json({ products: result.rows });
  } catch (error) { console.error('catalog', error); return NextResponse.json({ error: 'کاتالوگ در دسترس نیست؛ اتصال دیتابیس را بررسی کنید.' }, { status: 503 }); }
}
