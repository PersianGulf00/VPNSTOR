from app.bot.admin_panel import admin_home, ROLE_ACCESS


def test_admin_home_is_role_scoped():
    owner = admin_home("owner")
    operator = admin_home("operator")
    owner_data = {button.callback_data for row in owner.inline_keyboard for button in row}
    operator_data = {button.callback_data for row in operator.inline_keyboard for button in row}
    assert "adm:admins" in owner_data
    assert "adm:menu" in owner_data
    assert "adm:menu" not in operator_data
    assert "adm:orders" in operator_data
    assert "adm:reports" not in operator_data


def test_role_permissions_are_limited_to_assigned_sections():
    assert ROLE_ACCESS["catalog"] == {"products", "menu"}
    assert "withdrawals" not in ROLE_ACCESS["support"]
