"""Шаблоны сообщений бота. Русский язык, обычный текст, умеренные эмодзи."""

from __future__ import annotations

from datetime import date, datetime
from typing import Iterable, Sequence
from zoneinfo import ZoneInfo

from .config import Settings, ShopInfo
from .repository import Category, Order, OrderItem, Product, ProductSummary, PromoCode, StatusHistory
from .services.cart import CartLine, CartView
from .services.orders import (
    DELIVERY,
    PICKUP,
    delivery_label,
    payment_label,
    status_label,
    status_title,
)
from .utils import Page, clip, format_local_datetime, format_money, plural_ru

MAX = 4090


def _money(value: int) -> str:
    return format_money(value)


def main_menu(shop: ShopInfo, settings: Settings, cart_units: int) -> str:
    greeting = shop.greeting.format(
        hours=shop.hours,
        fee=_money(settings.delivery_fee_rub),
        free=_money(settings.free_delivery_from_rub),
        name=shop.name,
    )
    cart_line = (
        f"🛒 В корзине: {cart_units} {plural_ru(cart_units, 'позиция', 'позиции', 'позиций')}."
        if cart_units
        else "🛒 Корзина пока пуста."
    )
    return clip(f"{greeting}\n\n{cart_line}", MAX)


def categories_screen(page: Page[Category]) -> str:
    if not page.items:
        return "Меню пока пусто. Загляните чуть позже."
    lines = ["☕ Каталог", "", "Выберите категорию кнопкой ниже:"]
    if page.pages > 1:
        lines.extend(["", f"стр. {page.page}/{page.pages}"])
    return clip("\n".join(lines), MAX)


def category_screen(
    category: Category,
    page: Page[ProductSummary],
) -> str:
    emoji = f"{category.emoji} " if category.emoji else ""
    heading = f"{emoji}{category.title}"
    if not page.items:
        return clip(
            f"{heading}\n\nЗдесь пока пусто. Загляните в другие разделы.", MAX
        )
    lines = [heading, "", "Выберите товар кнопкой ниже:"]
    if page.pages > 1:
        lines.extend(["", f"стр. {page.page}/{page.pages}"])
    return clip("\n".join(lines), MAX)


def price_list_screen(items: Sequence[tuple[Category, ProductSummary]]) -> str:
    """Прайс-лист: цены в тексте, без дублирующих кнопок товаров."""

    if not items:
        return "📋 Прайс-лист\n\nПрайс-лист пока пуст."
    lines = ["📋 Прайс-лист", ""]
    current_category: int | None = None
    for category, product in items:
        if category.id != current_category:
            emoji = f"{category.emoji} " if category.emoji else ""
            lines.extend([f"{emoji}{category.title}", ""])
            current_category = category.id
        prefix = "от " if product.min_price_rub != product.price_rub else ""
        lines.append(f"• {product.title} — {prefix}{_money(product.min_price_rub)}")
    return clip("\n".join(lines).rstrip(), MAX)


def product_screen(
    product: Product,
    *,
    variant_title: str | None,
    addon_titles: Sequence[str],
    price_rub: int,
) -> str:
    lines = [f"☕ {product.title}", product.category_title, ""]
    if product.description:
        lines.extend([product.description, ""])
    if variant_title:
        lines.append(f"Размер: {variant_title}")
    if addon_titles:
        lines.append("Добавки: " + ", ".join(addon_titles))
    if variant_title or addon_titles:
        lines.append("")
    lines.append(f"Цена: {_money(price_rub)}")
    return clip("\n".join(lines), MAX)


def cart_line_text(line: CartLine, index: int) -> str:
    parts: list[str] = []
    if line.variant_title:
        parts.append(line.variant_title)
    if line.addons:
        parts.append(line.addons_text or "")
    details = f" ({'; '.join(part for part in parts if part)})" if parts else ""
    total = line.line_total_rub
    return (
        f"{index}. {line.product_title}{details}\n"
        f"   {line.qty} × {_money(line.current_unit_price_rub)} = {_money(total)}"
    )


def cart_screen(
    view: CartView,
    page: Page[CartLine],
    *,
    page_size: int,
    free_delivery_from: int,
) -> str:
    if not view.lines:
        return "🛒 Корзина пуста.\n\nЗагляните в меню — там есть кофе, выпечка и зёрна."

    lines = ["🛒 Корзина", ""]
    for offset, line in enumerate(page.items):
        index = (page.page - 1) * page_size + offset + 1
        if line.available:
            lines.append(cart_line_text(line, index))
        else:
            lines.append(
                f"{index}. {line.product_title} — недоступно\n"
                f"   {line.unavailable_reason}. Удалите позицию из корзины."
            )
        lines.append("")

    if page.pages > 1:
        lines.append(f"стр. {page.page}/{page.pages}")
    lines.append(f"Товары: {_money(view.subtotal_rub)}")

    missing = max(0, free_delivery_from - view.subtotal_rub)
    if missing:
        lines.append(f"До бесплатной доставки: ещё {_money(missing)}")
    else:
        lines.append("Доставка по центру будет бесплатной 🚚")
    return clip("\n".join(lines).rstrip(), MAX)


def checkout_type_screen(
    shop: ShopInfo,
    cart: CartView,
    *,
    delivery_fee: int,
    free_from: int,
) -> str:
    missing = max(0, free_from - cart.subtotal_rub)
    delivery_price = "бесплатно" if cart.subtotal_rub >= free_from else _money(delivery_fee)
    lines = [
        "Как получите заказ?",
        "",
        f"🏃 Самовывоз",
        f"{shop.address} · примерно {shop.pickup_ready_minutes} мин · бесплатно",
        "",
        "🚚 Доставка",
        f"{shop.delivery_zone} · примерно {shop.delivery_ready_minutes} мин",
        f"Стоимость: {delivery_price}, бесплатно от {_money(free_from)}",
    ]
    if missing:
        lines.append(f"До бесплатной доставки не хватает {_money(missing)}.")
    lines.extend(["", f"Товары: {_money(cart.subtotal_rub)}"])
    return clip("\n".join(lines), MAX)


def checkout_time_screen(delivery_type: str, shop: ShopInfo) -> str:
    minutes = (
        shop.delivery_ready_minutes if delivery_type == DELIVERY else shop.pickup_ready_minutes
    )
    if delivery_type == DELIVERY:
        hint = f"Доставим примерно за {minutes} минут."
    else:
        hint = f"Приготовим примерно за {minutes} минут."
    return clip(
        "Когда вам удобно?\n\n"
        f"Можно «как можно скорее» — {hint}\n"
        "Или выберите день и интервал.", MAX
    )


def checkout_slots_screen(day_label: str) -> str:
    return clip(
        f"Выберите время на {day_label}.\n\n"
        "Показаны только будущие интервалы. Если нужно другое время — вернитесь к выбору дня.",
        MAX,
    )


def ask_name(saved_name: str | None = None) -> str:
    hint = f"В прошлый раз вы представлялись как {saved_name}. " if saved_name else ""
    return f"Как вас зовут?\n\n{hint}Напишите имя (2–100 символов, буквы и дефис)."


def ask_phone(saved_phone: str | None = None) -> str:
    hint = ""
    if saved_phone:
        hint = f"Сохранённый номер: {saved_phone}. Можно отправить его снова.\n\n"
    return (
        "Телефон для связи.\n\n"
        f"{hint}Например: +7 999 123-45-67. Принимаем 8..., +7... и 7...."
    )


def ask_address() -> str:
    return (
        "Адрес доставки.\n\n"
        "Улица, дом, квартира или подъезд и этаж. Не короче 10 символов.\n"
        "Например: ул. Профсоюзная, 12, кв. 5"
    )


def ask_comment() -> str:
    return "Комментарий к заказу?\n\nДо 300 символов. Если не нужно — нажмите «Пропустить»."


def ask_promo() -> str:
    return "Есть промокод?\n\nНапишите код или нажмите «Пропустить»."


def ask_payment(subtotal_rub: int, discount_rub: int, delivery_fee_rub: int, total_rub: int) -> str:
    lines = ["Как оплатите заказ?", ""]
    if discount_rub:
        lines.append(f"Скидка: −{_money(discount_rub)}")
    if delivery_fee_rub:
        lines.append(f"Доставка: {_money(delivery_fee_rub)}")
    lines.extend(
        [
            f"Итого: {_money(total_rub)}",
            "",
            "Оплата картой или наличными при получении. Онлайн-оплаты нет.",
        ]
    )
    return clip("\n".join(lines), MAX)


def checkout_confirm_screen(
    *,
    shop: ShopInfo,
    tz: ZoneInfo,
    draft: dict,
    cart: CartView,
    subtotal_rub: int,
    discount_rub: int,
    delivery_fee_rub: int,
    total_rub: int,
    desired_label: str,
    promo_note: str | None = None,
    price_note: str | None = None,
) -> str:
    lines = ["Проверьте заказ", ""]
    if price_note:
        lines.extend([price_note, ""])
    lines.append("Состав:")
    for index, line in enumerate(cart.lines, start=1):
        parts = []
        if line.variant_title:
            parts.append(line.variant_title)
        if line.addons_text:
            parts.append(line.addons_text)
        details = f" ({'; '.join(parts)})" if parts else ""
        lines.append(
            f"• {line.product_title}{details} × {line.qty} — {_money(line.line_total_rub)}"
        )
    lines.extend(
        [
            "",
            f"Получение: {delivery_label(str(draft.get('delivery_type')))}",
        ]
    )
    if draft.get("delivery_type") == DELIVERY:
        lines.append(f"Адрес: {draft.get('address')}")
    lines.extend(
        [
            f"Время: {desired_label}",
            f"Имя: {draft.get('name')}",
            f"Телефон: {draft.get('phone')}",
        ]
    )
    if draft.get("comment"):
        lines.append(f"Комментарий: {draft.get('comment')}")
    lines.append(f"Оплата: {payment_label(str(draft.get('payment_method')))}")
    if promo_note:
        lines.append(promo_note)
    elif draft.get("promo_code"):
        lines.append(f"Промокод: {draft.get('promo_code')}")
    lines.extend(
        [
            "",
            f"Товары: {_money(subtotal_rub)}",
            f"Скидка: {_money(discount_rub)}",
            f"Доставка: {_money(delivery_fee_rub)}",
            f"Итого: {_money(total_rub)}",
        ]
    )
    return clip("\n".join(lines), MAX)


def order_success(order: Order, shop: ShopInfo, tz: ZoneInfo) -> str:
    lines = [
        "Заказ принят! 🎉",
        "",
        f"Код: {order.code}",
        f"Статус: {status_label(order.status)}",
        f"Получение: {delivery_label(order.delivery_type)}",
        f"Время: {format_local_datetime(order.desired_at, tz)}",
    ]
    if order.delivery_type == DELIVERY and order.address:
        lines.append(f"Адрес: {order.address}")
    else:
        lines.append(f"Забрать: {shop.address}")
    lines.extend(
        [
            f"Оплата: {payment_label(order.payment_method)}",
            f"Итого: {_money(order.total_rub)}",
            "",
            "Мы свяжемся с вами, если понадобится что-то уточнить. "
            "Статус заказа можно посмотреть в «Мои заказы».",
        ]
    )
    return clip("\n".join(lines), MAX)


def orders_list(orders: Sequence[Order], tz: ZoneInfo) -> str:
    if not orders:
        return "📦 Мои заказы\n\nПока пусто. Самое время выбрать что-нибудь в меню."
    return "📦 Мои заказы\n\nВыберите заказ кнопкой ниже, чтобы увидеть состав и историю."


def order_items_block(items: Sequence[OrderItem]) -> str:
    lines = ["Состав:"]
    for item in items:
        parts = []
        if item.variant_title:
            parts.append(item.variant_title)
        if item.addons_text:
            parts.append(item.addons_text)
        details = f" ({'; '.join(parts)})" if parts else ""
        lines.append(
            f"• {item.product_title}{details} × {item.qty} — {_money(item.line_total_rub)}"
        )
    return "\n".join(lines)


def status_history_block(history: Sequence[StatusHistory], tz: ZoneInfo) -> str:
    if not history:
        return "История статусов пока пуста."
    lines = ["История:"]
    for entry in history:
        lines.append(
            f"• {format_local_datetime(entry.created_at, tz)} — {status_label(entry.new_status)}"
        )
    return "\n".join(lines)


def order_card(
    order: Order,
    items: Sequence[OrderItem],
    history: Sequence[StatusHistory],
    *,
    shop: ShopInfo,
    tz: ZoneInfo,
    admin: bool = False,
) -> str:
    lines = [
        f"Заказ {order.code}",
        f"Статус: {status_label(order.status)}",
        f"Создан: {format_local_datetime(order.created_at, tz)}",
        "",
        f"Клиент: {order.customer_name}",
        f"Телефон: {order.phone}",
        f"Получение: {delivery_label(order.delivery_type)}",
    ]
    if order.delivery_type == DELIVERY:
        lines.append(f"Адрес: {order.address}")
    else:
        lines.append(f"Забрать: {shop.address}")
    lines.append(f"Время: {format_local_datetime(order.desired_at, tz)}")
    if order.comment:
        lines.append(f"Комментарий: {order.comment}")
    lines.extend(
        [
            "",
            order_items_block(items),
            "",
            f"Товары: {_money(order.subtotal_rub)}",
            f"Скидка: {_money(order.discount_rub)}",
            f"Доставка: {_money(order.delivery_fee_rub)}",
            f"Итого: {_money(order.total_rub)}",
            f"Оплата: {payment_label(order.payment_method)}",
        ]
    )
    if order.promo_code:
        lines.append(f"Промокод: {order.promo_code}")
    if admin:
        lines.extend(["", f"Клиент VK: id{order.user_id}"])
    lines.extend(["", status_history_block(history, tz)])
    return clip("\n".join(lines), MAX)


def delivery_info(shop: ShopInfo, settings: Settings) -> str:
    lines = [
        "🚚 Доставка и оплата",
        "",
        f"Зона: {shop.delivery_zone}.",
        f"Стоимость: {_money(settings.delivery_fee_rub)}.",
        f"Бесплатно при заказе от {_money(settings.free_delivery_from_rub)}.",
        f"Доставка примерно {shop.delivery_ready_minutes} минут, "
        f"самовывоз — примерно {shop.pickup_ready_minutes} минут.",
        "",
        f"Оплата: {shop.payment}.",
        "Онлайн-оплаты и чаевых нет.",
    ]
    return clip("\n".join(lines), MAX)


def contacts(shop: ShopInfo) -> str:
    lines = [
        "📍 Контакты",
        "",
        shop.full_name,
        f"{shop.city}, {shop.address}",
        f"Телефон: {shop.phone}",
        f"Часы работы: {shop.hours}",
        "",
        f"VK: {shop.vk_url}",
        f"Сайт: {shop.site_url}",
        f"Карта: {shop.map_url}",
        "",
        shop.contacts_note,
    ]
    return clip("\n".join(lines), MAX)


def about(shop: ShopInfo, promos: Sequence[PromoCode]) -> str:
    lines = ["ℹ️ О кофейне", "", shop.about, ""]
    if promos:
        lines.append("Промокоды:")
        for promo in promos:
            until = ""
            if promo.valid_until:
                try:
                    until = f", до {date.fromisoformat(promo.valid_until[:10]):%d.%m.%Y}"
                except ValueError:
                    until = ""
            minimum = f", от {_money(promo.min_total_rub)}" if promo.min_total_rub else ""
            lines.append(f"• {promo.code} — {promo.discount_percent}%{minimum}{until}")
    else:
        lines.append("Активных промокодов сейчас нет.")
    return clip("\n".join(lines), MAX)


def help_screen(*, is_admin: bool) -> str:
    lines = [
        "Помощь",
        "",
        "/start — главное меню",
        "/menu — меню",
        "/cart — корзина",
        "/prices — прайс-лист",
        "/orders — мои заказы",
        "/cancel — отменить оформление (корзина сохранится)",
        "/help — эта подсказка",
    ]
    if is_admin:
        lines.extend(
            [
                "",
                "Для администраторов:",
                "/admin — панель управления",
                "/order Z-... — найти заказ по коду",
            ]
        )
    return "\n".join(lines)


def promo_result_message(valid: bool, message: str) -> str:
    return ("✅ " if valid else "⚠️ ") + message


def admin_stats(stats, shop: ShopInfo) -> str:  # type: ignore[no-untyped-def]
    return clip(
        "🛠 Админ-панель\n\n"
        f"🆕 Новых заказов: {stats.new_count}\n"
        f"📅 Заказов за сегодня: {stats.today_count}\n"
        f"✔️ Завершено: {stats.completed_count}\n"
        f"💰 Выручка по завершённым: {_money(stats.revenue_rub)}\n"
        f"🧾 Средний чек: {_money(stats.average_check_rub)}\n\n"
        f"{shop.name}: панель доступна только в личных сообщениях.",
        MAX,
    )


def admin_new_orders(orders: Sequence[Order], page: Page[Order], tz: ZoneInfo) -> str:
    if not orders:
        return "🆕 Новых заказов нет.\n\nКак только поступит заказ, бот пришлёт уведомление."
    lines = ["🆕 Новые заказы", "", "Выберите заказ кнопкой ниже."]
    if page.pages > 1:
        lines.extend(["", f"Страница {page.page} из {page.pages}"])
    return clip("\n".join(lines), MAX)


def admin_order_changed(order: Order, old_status: str, tz: ZoneInfo) -> str:
    return clip(
        f"Статус заказа {order.code}: {status_label(old_status)} → {status_label(order.status)}\n"
        f"Обновлён: {format_local_datetime(order.updated_at, tz)}",
        MAX,
    )


def admin_order_notification(order: Order, items: Sequence[OrderItem], tz: ZoneInfo) -> str:
    lines = [
        "🆕 Новый заказ!",
        "",
        f"Код: {order.code}",
        f"Клиент: {order.customer_name}",
        f"Телефон: {order.phone}",
        f"Получение: {delivery_label(order.delivery_type)}",
    ]
    if order.delivery_type == DELIVERY:
        lines.append(f"Адрес: {order.address}")
    lines.extend(
        [
            f"Время: {format_local_datetime(order.desired_at, tz)}",
            f"Оплата: {payment_label(order.payment_method)}",
            f"Итого: {_money(order.total_rub)}",
        ]
    )
    if order.comment:
        lines.append(f"Комментарий: {order.comment}")
    lines.extend(["", order_items_block(items)])
    return clip("\n".join(lines), MAX)


def group_hint(shop: ShopInfo) -> str:
    return (
        "Привет! Чтобы посмотреть меню и собрать заказ, напишите мне в личные сообщения.\n\n"
        f"Кофейня «{shop.name}», {shop.address}."
    )


def admin_group_hint() -> str:
    return "Админ-панель работает только в личных сообщениях. Напишите мне в личку."


def unknown_command() -> str:
    return "Не понял команду. Откройте меню командой /menu или /help."
