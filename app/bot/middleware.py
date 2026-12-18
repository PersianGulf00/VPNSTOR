from collections import defaultdict,deque
from time import monotonic
from aiogram import BaseMiddleware
from aiogram.types import Update
class TelegramRateLimitMiddleware(BaseMiddleware):
    """Single-bot-worker sliding window. Uses Telegram numeric ID only; no message content is logged."""
    def __init__(self,limit:int=40,window_seconds:int=60):
        self.limit=limit;self.window=window_seconds;self.events=defaultdict(deque)
    async def __call__(self,handler,event:Update,data):
        source=event.message or event.callback_query or event.inline_query
        user=getattr(source,"from_user",None)
        if user is None: return await handler(event,data)
        now=monotonic(); bucket=self.events[user.id]
        while bucket and now-bucket[0]>=self.window: bucket.popleft()
        if len(bucket)>=self.limit:
            if event.message: await event.message.answer("درخواست‌های شما بیش از حد مجاز است؛ کمی بعد دوباره تلاش کنید.")
            elif event.callback_query: await event.callback_query.answer("لطفاً کمی صبر کنید.",show_alert=True)
            return None
        bucket.append(now)
        if len(self.events)>10000:
            for key,q in list(self.events.items()):
                if not q or now-q[-1]>=self.window: self.events.pop(key,None)
        return await handler(event,data)
