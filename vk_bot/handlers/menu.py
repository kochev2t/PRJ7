"""Главное меню и приветствие."""

from __future__ import annotations

import logging

from vkbottle.bot import Message, MessageEvent

from .. import keyboards, texts
from ..app import App

logger = logging.getLogger(__name__)


async def touch_user(app: App, message: Message) -> None:
    first_name = last_name = None
    try:
        user = await message.get_user()
        first_name = getattr(user, "first_name", None)
        last_name = getattr(user, "last_name", None)
    except Exception:
        logger.debug("Не удалось получить профиль пользователя %s", message.from_id)
    try:
        await app.repo.upsert_user(
            message.from_id, first_name=first_name, last_name=last_name
        )
    except Exception:
        logger.exception("Не удалось обновить пользователя %s", message.from_id)


async def show_main_menu(
    app: App,
    *,
    peer_id: int,
    event: MessageEvent | None = None,
    message: Message | None = None,
) -> None:
    units = await app.cart.count(peer_id)
    text = texts.main_menu(app.shop, app.settings, units)
    keyboard = keyboards.main_menu(units)
    if event is not None:
        await app.render_event(event, text, keyboard)
    elif message is not None:
        await message.answer(text, keyboard=keyboard)
    else:
        await app.send(peer_id, text, keyboard)


async def handle_start(app: App, message: Message) -> None:
    await app.clear_state(message.peer_id)
    await touch_user(app, message)
    await show_main_menu(app, peer_id=message.peer_id, message=message)


async def handle_menu(app: App, message: Message) -> None:
    await app.clear_state(message.peer_id)
    await show_main_menu(app, peer_id=message.peer_id, message=message)
