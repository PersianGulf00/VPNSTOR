from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.base import Session
from app.db.models import StoreSetting
from app.core.config import settings
async def get_setting(key:str,default:str="")->str:
    async with Session() as s:
        row=await s.get(StoreSetting,key)
        if row:return row.value
    if key=="shop_name": return settings.shop_name
    return default
