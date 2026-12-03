"""Inline-клавиатуры с короткими callback-данными."""

from __future__ import annotations

import json
from typing import Iterable, Sequence

from vkbottle import Callback, Keyboard, KeyboardButtonColor, OpenLink

from .config import ShopInfo
from .repository import Category, Order, Product, ProductSummary
from .services.cart import CartLine, CartView
from .utils import Page, button_label, check_payload, format_money


def _cb(label: str, data: str, color: KeyboardButtonColor | None = None) -> Callback:
    check_payload({"c": data})
    return Callback(button_label(label), {"c": data})


def _link(label: str, url: str) -> OpenLink:
    return OpenLink(button_label(label), url)


def _keyboard() -> Keyboard:
    return Keyboard(inline=True)


def _finish(keyboard: Keyboard) -> str:
    if len(keyboard.buttons) > 10:
        raise ValueError("В клавиатуре больше 10 рядов")
    for row in keyboard.buttons:
        if len(row) > 5:
            raise ValueError("В ряду клавиатуры больше 5 кнопок")
    return keyboard.get_json()


def main_menu(cart_units: int) -> str:
    kb = _keyboard()
    kb.add(_cb("☕ Каталог", "menu:catalog", KeyboardButtonColor.PRIMARY))
    kb.add(_cb(f"🛒 Корзина ({cart_units})", "menu:cart"))
    kb.row().add(_cb("📦 Мои заказы", "menu:orders"))
    kb.row().add(_cb("📋 Прайс-лист", "menu:prices"))
    kb.row().add(_cb("🚚 Доставка и оплата", "menu:delivery"))
    kb.row().add(_cb("📍 Контакты", "menu:contacts"))
    kb.row().add(_cb("ℹ️ О кофейне", "menu:about"))
    return _finish(kb)


def categories(page: Page[Category]) -> str:
    kb = _keyboard()
    for category in page.items:
        label = f"{category.emoji} {category.title}" if category.emoji else category.title
        kb.row().add(_cb(label, f"cat:{category.slug}", KeyboardButtonColor.SECONDARY))
    if page.pages > 1:
        kb.row()
        if page.page > 1:
            kb.add(_cb("◀", f"pg:cats:{page.page - 1}"))
        if page.page < page.pages:
            kb.add(_cb("▶", f"pg:cats:{page.page + 1}"))
    kb.row().add(_cb("🏠 В меню", "menu"))
    return _finish(kb)


def category_products(category: Category, page: Page[ProductSummary]) -> str:
    kb = _keyboard()
    # VK ограничивает число рядов inline-клавиатуры строже, чем некоторые
    # клиенты показывают в документации. Две позиции в одном ряду позволяют
    # вместить карточки категории, пагинацию и навигацию.
    for index, product in enumerate(page.items):
        if index % 2 == 0:
            kb.row()
        prefix = "от " if product.min_price_rub != product.price_rub else ""
        label = f"{product.title} · {prefix}{format_money(product.min_price_rub)}"
        kb.add(_cb(label, f"prd:{product.id}", KeyboardButtonColor.SECONDARY))
    if page.pages > 1:
        kb.row()
        if page.page > 1:
            kb.add(_cb("◀", f"pg:cat_{category.slug}:{page.page - 1}"))
        if page.page < page.pages:
            kb.add(_cb("▶", f"pg:cat_{category.slug}:{page.page + 1}"))
    kb.row().add(_cb("← Категории", "menu:catalog"))
    kb.add(_cb("🏠 В меню", "menu"))
    return _finish(kb)


def product_card(
    product: Product,
    *,
    variant_id: int | None,
    addon_ids: Iterable[int],
    price_rub: int,
) -> str:
    kb = _keyboard()
    selected_addons = set(addon_ids)

    if product.variants:
        kb.row()
        for variant in product.variants:
            mark = "• " if variant.id == variant_id else ""
            kb.add(
                _cb(
                    f"{mark}{variant.title}",
                    f"pvar:{product.id}:{variant.id}",
                    KeyboardButtonColor.PRIMARY
                    if variant.id == variant_id
                    else KeyboardButtonColor.SECONDARY,
                )
            )

    for addon in product.addons:
        active = addon.id in selected_addons
        label = f"{'✅ ' if active else ''}{addon.title} +{format_money(addon.price_rub)}"
        data = f"padd:rm:{addon.id}" if active else f"padd:{product.id}:{addon.id}"
        kb.row().add(_cb(label, data, KeyboardButtonColor.POSITIVE if active else KeyboardButtonColor.SECONDARY))

    kb.row().add(
        _cb(
            f"🛒 В корзину — {format_money(price_rub)}",
            f"add:{product.id}:{variant_id or 0}",
            KeyboardButtonColor.POSITIVE,
        )
    )
    kb.row().add(_cb("← Назад", f"cat:{product.category_slug}"))
    kb.add(_cb("🏠 В меню", "menu"))
    return _finish(kb)


def cart(
    view: CartView,
    page: Page[CartLine],
    *,
    page_size: int,
) -> str:
    kb = _keyboard()
    if not view.lines:
        kb.add(_cb("☕ В меню", "menu:catalog", KeyboardButtonColor.PRIMARY))
        kb.row().add(_cb("🏠 В меню", "menu"))
        return _finish(kb)

    for line in page.items:
        kb.row()
        if line.available:
            kb.add(_cb("−", f"cart:dec:{line.item_id}"))
            kb.add(_cb("+", f"cart:inc:{line.item_id}"))
        kb.add(_cb("🗑", f"cart:del:{line.item_id}", KeyboardButtonColor.NEGATIVE))

    if page.pages > 1:
        kb.row()
        if page.page > 1:
            kb.add(_cb("◀", f"pg:cart:{page.page - 1}"))
        if page.page < page.pages:
            kb.add(_cb("▶", f"pg:cart:{page.page + 1}"))

    kb.row().add(_cb("Очистить", "cart:clear"))
    kb.add(_cb("Оформить заказ", "chk", KeyboardButtonColor.POSITIVE))
    kb.row().add(_cb("← Каталог", "menu:catalog"))
    kb.add(_cb("🏠 В меню", "menu"))
    return _finish(kb)


def checkout_type() -> str:
    kb = _keyboard()
    kb.add(_cb("🏃 Самовывоз", "chk:type:pickup", KeyboardButtonColor.PRIMARY))
    kb.row().add(_cb("🚚 Доставка", "chk:type:delivery", KeyboardButtonColor.PRIMARY))
    kb.row().add(_cb("← Назад в корзину", "menu:cart"))
    kb.add(_cb("Отмена", "chk:cancel", KeyboardButtonColor.NEGATIVE))
    return _finish(kb)


def checkout_days(days: Sequence, delivery_type: str) -> str:  # type: ignore[type-arg]
    kb = _keyboard()
    kb.add(_cb("⚡ Как можно скорее", "chk:asap", KeyboardButtonColor.POSITIVE))
    for day in days:
        kb.row().add(_cb(day.day_label, f"chk:date:{day.day.isoformat()}"))
    kb.row().add(_cb("← Назад", "chk:type"))
    kb.add(_cb("Отмена", "chk:cancel", KeyboardButtonColor.NEGATIVE))
    return _finish(kb)


def checkout_slots(day, slots: Sequence, delivery_type: str) -> str:  # type: ignore[type-arg]
    kb = _keyboard()
    kb.add(_cb("⚡ Как можно скорее", "chk:asap", KeyboardButtonColor.POSITIVE))
    row_count = 0
    for index, slot in enumerate(slots):
        if index % 5 == 0:
            kb.row()
            row_count += 1
        kb.add(_cb(slot.hhmm, f"chk:slot:{slot.hhmm}"))
    kb.row().add(_cb("← Другой день", "chk:time"))
    kb.add(_cb("Отмена", "chk:cancel", KeyboardButtonColor.NEGATIVE))
    return _finish(kb)


def _back_cancel(back_data: str) -> str:
    kb = _keyboard()
    kb.add(_cb("← Назад", back_data))
    kb.add(_cb("Отмена", "chk:cancel", KeyboardButtonColor.NEGATIVE))
    return _finish(kb)


def checkout_name() -> str:
    return _back_cancel("chk:time")


def checkout_phone() -> str:
    return _back_cancel("chk:back")


def checkout_address() -> str:
    return _back_cancel("chk:back")


def checkout_comment() -> str:
    kb = _keyboard()
    kb.add(_cb("Пропустить", "chk:skip", KeyboardButtonColor.SECONDARY))
    kb.row().add(_cb("← Назад", "chk:back"))
    kb.add(_cb("Отмена", "chk:cancel", KeyboardButtonColor.NEGATIVE))
    return _finish(kb)


def checkout_promo() -> str:
    kb = _keyboard()
    kb.add(_cb("Пропустить", "chk:skip", KeyboardButtonColor.SECONDARY))
    kb.row().add(_cb("← Назад", "chk:back"))
    kb.add(_cb("Отмена", "chk:cancel", KeyboardButtonColor.NEGATIVE))
    return _finish(kb)


def checkout_payment() -> str:
    kb = _keyboard()
    kb.add(_cb("💳 Картой", "chk:pay:card", KeyboardButtonColor.PRIMARY))
    kb.row().add(_cb("💵 Наличными", "chk:pay:cash", KeyboardButtonColor.PRIMARY))
    kb.row().add(_cb("← Назад", "chk:back"))
    kb.add(_cb("Отмена", "chk:cancel", KeyboardButtonColor.NEGATIVE))
    return _finish(kb)


def checkout_confirm() -> str:
    kb = _keyboard()
    kb.add(_cb("✅ Подтвердить", "chk:confirm", KeyboardButtonColor.POSITIVE))
    kb.row().add(_cb("← Изменить", "chk:edit"))
    kb.add(_cb("Отмена", "chk:cancel", KeyboardButtonColor.NEGATIVE))
    return _finish(kb)


def orders_list(orders: Sequence[Order]) -> str:
    kb = _keyboard()
    for order in orders:
        kb.row().add(
            _cb(
                f"{order.code} · {format_money(order.total_rub)}",
                f"ord:{order.id}",
                KeyboardButtonColor.SECONDARY,
            )
        )
    kb.row().add(_cb("🏠 В меню", "menu"))
    return _finish(kb)


def order_card(order: Order, *, can_cancel: bool) -> str:
    kb = _keyboard()
    if can_cancel:
        kb.add(_cb("Отменить заказ", f"ord:cancel:{order.id}", KeyboardButtonColor.NEGATIVE))
        kb.row()
    kb.add(_cb("← Мои заказы", "menu:orders"))
    kb.add(_cb("🏠 В меню", "menu"))
    return _finish(kb)


def success(order_id: int, cart_units: int) -> str:
    kb = _keyboard()
    kb.add(_cb("📦 Мои заказы", f"ord:{order_id}", KeyboardButtonColor.PRIMARY))
    kb.row().add(_cb(f"🛒 Корзина ({cart_units})", "menu:cart"))
    kb.row().add(_cb("🏠 В меню", "menu"))
    return _finish(kb)


def info_back(to_orders: bool = False) -> str:
    kb = _keyboard()
    if to_orders:
        kb.add(_cb("← Мои заказы", "menu:orders"))
    kb.add(_cb("🏠 В меню", "menu"))
    return _finish(kb)


def contacts(shop: ShopInfo) -> str:
    kb = _keyboard()
    kb.add(_link("📞 Позвонить", f"tel:{shop.phone}"))
    kb.row()
    kb.add(_link("💬 Мы во VK", shop.vk_url))
    kb.row().add(_link("🗺 На карте", shop.map_url))
    kb.row().add(_cb("🏠 В меню", "menu"))
    return _finish(kb)


def admin_main() -> str:
    kb = _keyboard()
    kb.add(_cb("🆕 Новые заказы", "adm:new", KeyboardButtonColor.PRIMARY))
    kb.row().add(_cb("🏠 В меню", "menu"))
    return _finish(kb)


def admin_new_orders(orders: Sequence[Order], page: Page[Order]) -> str:
    kb = _keyboard()
    for order in orders:
        kb.row().add(
            _cb(
                f"{order.code} · {format_money(order.total_rub)}",
                f"adm:ord:{order.id}",
                KeyboardButtonColor.SECONDARY,
            )
        )
    if page.pages > 1:
        kb.row()
        if page.page > 1:
            kb.add(_cb("◀", f"pg:adm_new:{page.page - 1}"))
        if page.page < page.pages:
            kb.add(_cb("▶", f"pg:adm_new:{page.page + 1}"))
    kb.row().add(_cb("← Админ-панель", "adm"))
    kb.add(_cb("🏠 В меню", "menu"))
    return _finish(kb)


_STATUS_BUTTONS = {
    "accepted": ("✅ Принять", KeyboardButtonColor.POSITIVE),
    "preparing": ("👨‍🍳 Готовить", KeyboardButtonColor.PRIMARY),
    "ready": ("🔔 Готов", KeyboardButtonColor.POSITIVE),
    "delivering": ("🚚 В доставку", KeyboardButtonColor.PRIMARY),
    "completed": ("✔️ Завершить", KeyboardButtonColor.POSITIVE),
    "cancelled": ("✖️ Отменить", KeyboardButtonColor.NEGATIVE),
}


def admin_order(order: Order, next_statuses: Sequence[str]) -> str:
    kb = _keyboard()
    for status in next_statuses:
        label, color = _STATUS_BUTTONS[status]
        kb.row().add(_cb(label, f"adm:st:{order.id}:{status}", color))
    kb.row().add(_cb("← Новые заказы", "adm:new"))
    kb.add(_cb("🏠 В меню", "menu"))
    return _finish(kb)


def stale_menu() -> str:
    return main_menu(0)
