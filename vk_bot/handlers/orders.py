"""«Мои заказы»: список, карточка и отмена."""

from __future__ import annotations

import logging

from vkbottle.bot import MessageEvent

from .. import keyboards, texts
from ..app import App
from ..services import OrderError
from ..services.orders import customer_can_cancel
from ..utils import format_money

logger = logging.getLogger(__name__)


async def show_orders(
    app: App,
    *,
    peer_id: int,
    event: MessageEvent | None = None,
) -> None:
    orders = await app.repo.user_orders(peer_id, limit=5)
    text = texts.orders_list(orders, app.settings.tzinfo)
    keyboard = keyboards.orders_list(orders)
    if event is not None:
        await app.render_event(event, text, keyboard)
    else:
        await app.send(peer_id, text, keyboard)


async def show_order(
    app: App,
    event: MessageEvent,
    order_id: int,
) -> str | None:
    order = await app.repo.order(order_id)
    if order is None or order.user_id != event.user_id:
        await show_orders(app, peer_id=event.peer_id, event=event)
        return "Заказ не найден"

    items = await app.repo.order_items(order.id)
    history = await app.repo.status_history(order.id)
    text = texts.order_card(
        order, items, history, shop=app.shop, tz=app.settings.tzinfo
    )
    keyboard = keyboards.order_card(
        order, can_cancel=customer_can_cancel(order.status)
    )
    await app.render_event(event, text, keyboard)
    return None


async def cancel_order(app: App, event: MessageEvent, order_id: int) -> str | None:
    order = await app.repo.order(order_id)
    if order is None or order.user_id != event.user_id:
        return "Заказ не найден"
    try:
        updated = await app.orders.cancel_by_customer(order.id, event.user_id)
    except OrderError as exc:
        await show_order(app, event, order_id)
        return exc.message

    logger.info("Клиент %s отменил заказ %s", event.user_id, updated.code)
    await show_order(app, event, updated.id)

    for admin_id in app.settings.admin_ids:
        try:
            await app.send(
                admin_id,
                f"Клиент отменил заказ {updated.code}. Сумма: {format_money(updated.total_rub)}.",
            )
        except Exception:
            logger.warning("Не удалось уведомить админа %s об отмене %s", admin_id, updated.code)
    return "Заказ отменён"
