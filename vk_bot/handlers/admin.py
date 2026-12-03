"""Админ-панель: сводка, новые заказы, статусы, поиск."""

from __future__ import annotations

import logging

from vkbottle.bot import Message, MessageEvent

from .. import keyboards, texts
from ..app import App
from ..repository import Order
from ..services import OrderError, TransitionError
from ..services.orders import (
    allowed_next_statuses,
    customer_can_cancel,
    status_title,
)
from ..utils import Page, format_money, local_day_bounds_utc, local_now

logger = logging.getLogger(__name__)

ADMIN_PAGE_SIZE = 5


def is_admin(app: App, user_id: int) -> bool:
    return app.is_admin(user_id)


async def show_admin(app: App, *, peer_id: int, event: MessageEvent | None = None) -> None:
    today = local_now(app.settings.tzinfo).date()
    start, end = local_day_bounds_utc(today, app.settings.tzinfo)
    stats = await app.repo.stats(today_start=start, today_end=end)
    text = texts.admin_stats(stats, app.shop)
    keyboard = keyboards.admin_main()
    if event is not None:
        await app.render_event(event, text, keyboard)
    else:
        await app.send(peer_id, text, keyboard)


async def show_new_orders(
    app: App,
    *,
    peer_id: int,
    event: MessageEvent | None = None,
    page: int = 1,
) -> None:
    total = await app.repo.count_orders_by_status("new")
    pages = max(1, (total + ADMIN_PAGE_SIZE - 1) // ADMIN_PAGE_SIZE)
    current = min(max(1, page), pages)
    orders = await app.repo.orders_by_status(
        "new", limit=ADMIN_PAGE_SIZE, offset=(current - 1) * ADMIN_PAGE_SIZE
    )
    paged = Page(items=orders, page=current, pages=pages, total=total)
    text = texts.admin_new_orders(orders, paged, app.settings.tzinfo)
    keyboard = keyboards.admin_new_orders(orders, paged)
    if event is not None:
        await app.render_event(event, text, keyboard)
    else:
        await app.send(peer_id, text, keyboard)


async def _admin_order_payload(app: App, order_id: int) -> tuple[Order, str, str] | None:
    order = await app.repo.order(order_id)
    if order is None:
        return None
    items = await app.repo.order_items(order.id)
    history = await app.repo.status_history(order.id)
    text = texts.order_card(
        order, items, history, shop=app.shop, tz=app.settings.tzinfo, admin=True
    )
    keyboard = keyboards.admin_order(
        order, allowed_next_statuses(order.status, order.delivery_type)
    )
    return order, text, keyboard


async def show_admin_order(app: App, event: MessageEvent, order_id: int) -> str | None:
    payload = await _admin_order_payload(app, order_id)
    if payload is None:
        await show_new_orders(app, peer_id=event.peer_id, event=event)
        return "Заказ не найден"
    _, text, keyboard = payload
    await app.render_event(event, text, keyboard)
    return None


async def change_status(
    app: App,
    event: MessageEvent,
    order_id: int,
    new_status: str,
) -> str | None:
    if not is_admin(app, event.user_id):
        return "Нет доступа"
    try:
        old, updated = await app.orders.change_status(
            order_id, new_status, changed_by=event.user_id
        )
    except TransitionError as exc:
        await show_admin_order(app, event, order_id)
        return exc.message
    except OrderError as exc:
        return exc.message

    logger.info(
        "Админ %s сменил статус заказа %s: %s -> %s",
        event.user_id,
        updated.code,
        old.status,
        updated.status,
    )
    await _notify_client(app, old, updated)
    await show_admin_order(app, event, order_id)
    return f"Статус: {status_title(updated.status)}"


async def _notify_client(app: App, old: Order, updated: Order) -> None:
    text = texts.admin_order_changed(updated, old.status, app.settings.tzinfo)
    keyboard = keyboards.order_card(updated, can_cancel=customer_can_cancel(updated.status))
    await app.notify_user(updated.user_id, text, keyboard)


async def search_order(app: App, message: Message, raw_code: str) -> None:
    code = raw_code.strip().split(maxsplit=1)[0] if raw_code.strip() else ""
    if not code:
        await message.answer("Укажите код заказа: /order Z-261203-0042")
        return
    order = await app.repo.order_by_code(code)
    if order is None:
        await message.answer(f"Заказ {code.upper()} не найден.")
        return
    payload = await _admin_order_payload(app, order.id)
    if payload is None:
        await message.answer("Заказ не найден.")
        return
    _, text, keyboard = payload
    await message.answer(text, keyboard=keyboard)


async def admin_new_order_notification(app: App, order: Order) -> None:
    items = await app.repo.order_items(order.id)
    text = texts.admin_order_notification(order, items, app.settings.tzinfo)
    keyboard = keyboards.admin_order(
        order, allowed_next_statuses(order.status, order.delivery_type)
    )
    for admin_id in app.settings.admin_ids:
        try:
            await app.send(admin_id, text, keyboard)
        except Exception:
            logger.warning("Не удалось уведомить админа %s о заказе %s", admin_id, order.code)


async def notify_cancel_to_admins(app: App, order: Order) -> None:
    for admin_id in app.settings.admin_ids:
        try:
            await app.send(
                admin_id,
                f"Клиент отменил заказ {order.code}. Сумма: {format_money(order.total_rub)}.",
            )
        except Exception:
            logger.warning("Не удалось уведомить админа %s об отмене %s", admin_id, order.code)
