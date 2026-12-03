"""Корзина: просмотр и изменение количества."""

from __future__ import annotations

from vkbottle.bot import MessageEvent

from .. import keyboards, texts
from ..app import App
from ..services import CartError
from ..utils import paginate

CART_PAGE_SIZE = 5


async def show_cart(
    app: App,
    *,
    peer_id: int,
    event: MessageEvent | None = None,
    page: int = 1,
) -> None:
    view = await app.cart.lines(peer_id)
    paged = paginate(view.lines, page, CART_PAGE_SIZE)
    text = texts.cart_screen(
        view,
        paged,
        page_size=CART_PAGE_SIZE,
        free_delivery_from=app.settings.free_delivery_from_rub,
    )
    keyboard = keyboards.cart(view, paged, page_size=CART_PAGE_SIZE)
    if event is not None:
        await app.render_event(event, text, keyboard)
    else:
        await app.send(peer_id, text, keyboard)


async def handle_cart_action(
    app: App,
    event: MessageEvent,
    action: str,
) -> str | None:
    """Обработать cart:inc/dec/del/clear. Возвращает snackbar."""

    if action == "cart" or action == "menu:cart":
        await show_cart(app, peer_id=event.peer_id, event=event)
        return None

    if action == "cart:clear":
        await app.cart.clear(event.user_id)
        await show_cart(app, peer_id=event.peer_id, event=event)
        return "Корзина очищена"

    parts = action.split(":")
    if len(parts) != 3 or parts[0] != "cart":
        return "Кнопка устарела"
    operation, raw_id = parts[1], parts[2]
    try:
        item_id = int(raw_id)
    except ValueError:
        return "Кнопка устарела"

    if operation == "inc":
        await app.cart.change_qty(event.user_id, item_id, 1)
        message = "Количество увеличено"
    elif operation == "dec":
        await app.cart.change_qty(event.user_id, item_id, -1)
        message = "Количество уменьшено"
    elif operation == "del":
        await app.cart.remove(event.user_id, item_id)
        message = "Позиция удалена"
    else:
        return "Кнопка устарела"

    await show_cart(app, peer_id=event.peer_id, event=event)
    return message


async def add_and_refresh(app: App, event: MessageEvent, product_id: int, variant_id: int | None) -> None:
    await app.cart.add(event.user_id, product_id, variant_id, [])
    await show_cart(app, peer_id=event.peer_id, event=event)
