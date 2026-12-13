import Link from 'next/link';
import { ArrowRight, CircleHelp, Shield } from 'lucide-react';
export default function NotFound(){return <main className="not-found"><div className="brand-mark"><Shield size={24}/></div><span className="eyebrow">VPN STORE · خطای ۴۰۴</span><h1>این مسیر در شبکه پیدا نشد</h1><p>آدرس را بررسی کنید یا از صفحه اصلی دوباره شروع کنید.</p><Link className="btn btn-primary" href="/"><ArrowRight size={16}/> بازگشت به خانه</Link><CircleHelp className="not-found-icon" size={150}/></main>}
