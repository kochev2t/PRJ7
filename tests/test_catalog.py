import json

from vk_bot.keyboards import categories, main_menu
from vk_bot.repository import Category
from vk_bot.utils import paginate


def test_category_buttons_use_stable_slugs_and_price_button_exists():
    page = paginate(
        [Category(1, "coffee", "Кофе", "☕", 10)], 1, 6
    )
    data = json.loads(categories(page))
    assert data["buttons"][0][0]["action"]["payload"] == {"c": "cat:coffee"}
    menu = json.loads(main_menu(0))
    payloads = [button["action"].get("payload", {}) for row in menu["buttons"] for button in row]
    assert any(payload.get("c") == "menu:prices" for payload in payloads)


def test_category_keyboard_keeps_rows_compact():
    from vk_bot.keyboards import category_products
    from vk_bot.repository import ProductSummary

    category = Category(1, "coffee", "Кофе", "☕", 10)
    products = [
        ProductSummary(i, str(i), f"Товар {i}", None, 100, 100, i)
        for i in range(1, 7)
    ]
    data = json.loads(category_products(category, paginate(products, 1, 6)))
    assert len(data["buttons"]) <= 6
    assert all(len(row) <= 5 for row in data["buttons"])
