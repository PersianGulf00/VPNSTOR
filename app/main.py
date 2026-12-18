import asyncio, logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.redis import RedisStorage
from app.core.config import settings
from app.db.base import engine
from app.admin import router as admin_router
from app.bot.handlers import router
from app.bot.admin_panel import router as telegram_admin_router
from app.bot.middleware import TelegramRateLimitMiddleware
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
@asynccontextmanager
async def lifespan(app:FastAPI):
    yield
    await engine.dispose()
app=FastAPI(title="VPNSTOR",lifespan=lifespan)
app.include_router(admin_router)
@app.get("/health")
async def health(): return {"status":"ok"}
async def run_bot():
    if not settings.bot_token: raise RuntimeError("BOT_TOKEN is required to run the bot")
    bot=Bot(settings.bot_token); storage=RedisStorage.from_url(settings.redis_url); dp=Dispatcher(storage=storage); dp.update.outer_middleware(TelegramRateLimitMiddleware()); dp.include_router(telegram_admin_router); dp.include_router(router)
    try: await dp.start_polling(bot)
    finally:
        await storage.close(); await bot.session.close()
if __name__=="__main__": asyncio.run(run_bot())
