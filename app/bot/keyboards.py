from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
MENU=[("🛍 فروشگاه خدمات دیجیتال","shop"),("⭐ تلگرام پریمیوم","premium"),("✨ تلگرام استارز","stars"),("💎 خرید و فروش TON","ton"),("🖼 بازار NFT و گیفت","nft"),("👤 خدمات اکانت تلگرام","account"),("💼 کیف پول","wallet"),("➕ افزایش موجودی","deposit"),("📤 برداشت","withdraw"),("📜 سفارش‌های من","orders"),("🧾 پشتیبانی","support"),("🎁 دعوت دوستان","referral"),("📖 قوانین و راهنما","help")]
def main_menu():
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t,callback_data="menu:"+k)] for t,k in MENU])
def back(): return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ بازگشت",callback_data="home")]])
