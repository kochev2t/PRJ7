"""Единый маршрутизатор пользовательских действий."""

from __future__ import annotations

import logging

from vkbottle.bot import Message, MessageEvent

from .. import keyboards, texts
from ..app import App
from ..services import CartError, ServiceError
from ..states import CHECKOUT_STATES
from . import admin, cart, catalog, checkout, common, info, menu, orders, product

logger = logging.getLogger(__name__)


async def handle_message(app: App, message: Message) -> None:
    """Обработать входящее сообщение, учитывая личный чат и FSM."""

    if common.is_group(message):
        if not common.group_addressed(app, message):
            return
        # В группах бот только подсказывает, где открыть меню.
        await message.answer(
            admin.admin_group_hint() if (message.text or "").strip().lower().startswith("/admin")
            else texts.group_hint(app.shop)
        )
        return

    await menu.touch_user(app, message)
    raw_text = (message.text or "").strip()
    command = common.command_name(raw_text)
    # В интерфейсе VK кнопка «Начать» иногда приходит обычным текстом,
    # без команды /start. Обрабатываем оба варианта одинаково.
    if command == "/start" or raw_text.casefold() in {"начать", "start"}:
        await menu.handle_start(app, message)
        return
    if command == "/help":
        await message.answer(texts.help_screen(is_admin=app.is_admin(message.from_id)), keyboard=keyboards.info_back())
        return
    if command == "/cancel":
        await app.clear_state(message.peer_id)
        await message.answer("Оформление отменено. Корзина сохранена.", keyboard=keyboards.main_menu(await app.cart.count(message.from_id)))
        return
    if command == "/menu":
        await menu.handle_menu(app, message)
        return
    if command == "/cart":
        await cart.show_cart(app, peer_id=message.peer_id)
        return
    if command in {"/prices", "/price"}:
        await catalog.show_price_list(app, peer_id=message.peer_id)
        return
    if command == "/orders":
        await orders.show_orders(app, peer_id=message.peer_id)
        return
    if command == "/admin":
        if app.is_admin(message.from_id):
            await admin.show_admin(app, peer_id=message.peer_id)
        else:
            await message.answer("Нет доступа.")
        return
    if command == "/order":
        if app.is_admin(message.from_id):
            raw = (message.text or "").split(maxsplit=1)
            await admin.search_order(app, message, raw[1] if len(raw) > 1 else "")
        else:
            await message.answer("Нет доступа.")
        return

    state_peer = await app.state(message.peer_id)
    if state_peer is not None and state_peer.state in CHECKOUT_STATES:
        await checkout.handle_text(app, message, state_peer)
        return

    await message.answer(texts.unknown_command(), keyboard=keyboards.main_menu(await app.cart.count(message.from_id)))


async def handle_callback(app: App, event: MessageEvent) -> None:
    """Маршрутизировать компактный payload inline-кнопки."""

    action = common.event_payload(event)
    if not action:
        await app.answer_event(event, "Кнопка устарела")
        return
    try:
        snackbar: str | None = None
        if action in {"menu", "menu:catalog"}:
            if action == "menu":
                await menu.show_main_menu(app, peer_id=event.peer_id, event=event)
            else:
                await catalog.show_categories(app, peer_id=event.peer_id, event=event)
        elif action.startswith("pg:cats:"):
            await catalog.show_categories(app, peer_id=event.peer_id, event=event, page=int(action.rsplit(":", 1)[1]))
        elif action.startswith("cat:"):
            await catalog.show_category(app, peer_id=event.peer_id, event=event, slug=action.split(":", 1)[1])
        elif action.startswith("pg:cat_"):
            _, rest = action.split("pg:cat_", 1)
            slug, page = rest.rsplit(":", 1)
            await catalog.show_category(app, peer_id=event.peer_id, event=event, slug=slug, page=int(page))
        elif action.startswith("prd:"):
            snackbar = await product.show_product(app, event, int(action.split(":", 1)[1]))
        elif action.startswith("pvar:"):
            _, product_id, variant_id = action.split(":")
            snackbar = await product.select_variant(app, event, int(product_id), int(variant_id))
        elif action.startswith("padd:"):
            parts = action.split(":")
            if parts[1] == "rm":
                draft = app.product_drafts.get(event.user_id)
                snackbar = await product.toggle_addon(app, event, draft.product_id if draft else 0, int(parts[2]), remove=True)
            else:
                snackbar = await product.toggle_addon(app, event, int(parts[1]), int(parts[2]))
        elif action.startswith("add:"):
            _, product_id, variant_id = action.split(":")
            snackbar = await product.add_to_cart(app, event, int(product_id), int(variant_id) or None)
            await product.show_product(app, event, int(product_id))
        elif action.startswith("cart:") or action == "menu:cart":
            snackbar = await cart.handle_cart_action(app, event, action)
        elif action == "chk" or action.startswith("chk:"):
            snackbar = await checkout.handle_callback(app, event, action)
        elif action == "menu:orders":
            await orders.show_orders(app, peer_id=event.peer_id, event=event)
        elif action == "menu:prices":
            await catalog.show_price_list(app, peer_id=event.peer_id, event=event)
        elif action.startswith("ord:cancel:"):
            snackbar = await orders.cancel_order(app, event, int(action.rsplit(":", 1)[1]))
        elif action.startswith("ord:"):
            snackbar = await orders.show_order(app, event, int(action.split(":", 1)[1]))
        elif action == "menu:delivery":
            await info.show_delivery(app, peer_id=event.peer_id, event=event)
        elif action == "menu:contacts":
            await info.show_contacts(app, peer_id=event.peer_id, event=event)
        elif action == "menu:about":
            await info.show_about(app, peer_id=event.peer_id, event=event)
        elif action == "adm":
            if app.is_admin(event.user_id):
                await admin.show_admin(app, peer_id=event.peer_id, event=event)
            else:
                snackbar = "Нет доступа"
        elif action == "adm:new":
            if app.is_admin(event.user_id):
                await admin.show_new_orders(app, peer_id=event.peer_id, event=event)
            else:
                snackbar = "Нет доступа"
        elif action.startswith("pg:adm_new:") and app.is_admin(event.user_id):
            await admin.show_new_orders(app, peer_id=event.peer_id, event=event, page=int(action.rsplit(":", 1)[1]))
        elif action.startswith("adm:ord:") and app.is_admin(event.user_id):
            await admin.show_admin_order(app, event, int(action.rsplit(":", 1)[1]))
        elif action.startswith("adm:st:") and app.is_admin(event.user_id):
            _, _, order_id, status = action.split(":")
            snackbar = await admin.change_status(app, event, int(order_id), status)
        else:
            snackbar = "Кнопка устарела"
        await app.answer_event(event, snackbar)
    except (ValueError, CartError, ServiceError) as exc:
        logger.info("Некорректное действие callback %s: %s", action, exc)
        await app.answer_event(event, getattr(exc, "message", str(exc)))
    except Exception:
        logger.exception("Ошибка обработки callback %s", action)
        await app.answer_event(event, "Не удалось выполнить действие. Попробуйте ещё раз.")
