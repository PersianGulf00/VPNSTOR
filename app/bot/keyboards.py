from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from sqlalchemy import select
from app.db.base import Session
from app.db.models import MenuButton

DEFAULT_MENU=[
 ("shop","فروشگاه خدمات دیجیتال","primary",0,True),("premium","تلگرام پریمیوم","danger",1,False),
 ("stars","تلگرام استارز","danger",2,False),("ton","خرید و فروش TON","success",3,False),
 ("gifts","خرید گیفت تلگرام","success",4,False),("nft","NFT و Collectible Gifts","primary",5,False),
 ("account","خدمات اکانت تلگرام","primary",6,False),("star_services","مدیریت استارز","success",7,False),
 ("wallet","کیف پول","primary",8,False),("deposit","افزایش موجودی","success",9,False),
 ("withdraw","برداشت","danger",10,False),("transactions","سوابق تراکنش‌ها","primary",11,False),
 ("orders","سفارش‌های من","primary",12,False),("support","پشتیبانی و ثبت تیکت","danger",13,False),
 ("referral","دعوت دوستان","success",14,False),("help","قوانین و راهنما","primary",15,True),
]
def _keyboard(items):
    rows=[]; row=[]
    for item in items:
        button=InlineKeyboardButton(text=item.label,callback_data="menu:"+item.key,style=item.style,
            icon_custom_emoji_id=item.icon_custom_emoji_id)
        if item.wide:
            if row: rows.append(row);row=[]
            rows.append([button])
        else:
            row.append(button)
            if len(row)==2: rows.append(row);row=[]
    if row: rows.append(row)
    return InlineKeyboardMarkup(inline_keyboard=rows)
async def main_menu():
    async with Session() as s:
        items=(await s.scalars(select(MenuButton).where(MenuButton.active.is_(True)).order_by(MenuButton.sort_order,MenuButton.id))).all()
    if items: return _keyboard(items)
    # Safe fallback for first start before migration/seed; same callbacks remain functional.
    class Item:
        def __init__(self,row): self.key,self.label,self.style,_,self.wide=row;self.icon_custom_emoji_id=None
    return _keyboard([Item(row) for row in DEFAULT_MENU])
def back(): return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ بازگشت",callback_data="home")]])
