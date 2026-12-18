from aiogram.types import InlineKeyboardButton

def test_telegram_color_and_premium_emoji_fields_are_serialized():
    button=InlineKeyboardButton(text="خرید ویژه",callback_data="menu:shop",style="success",icon_custom_emoji_id="5368324170671202286")
    payload=button.model_dump(exclude_none=True)
    assert payload["style"]=="success"
    assert payload["icon_custom_emoji_id"]=="5368324170671202286"
