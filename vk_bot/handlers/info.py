"""Информационные экраны: доставка, контакты, о кофейне."""

from __future__ import annotations

from vkbottle.bot import MessageEvent

from .. import keyboards, texts
from ..app import App


async def show_delivery(app: App, *, peer_id: int, event: MessageEvent | None = None) -> None:
    text = texts.delivery_info(app.shop, app.settings)
    keyboard = keyboards.info_back()
    if event is not None:
        await app.render_event(event, text, keyboard)
    else:
        await app.send(peer_id, text, keyboard)


async def show_contacts(app: App, *, peer_id: int, event: MessageEvent | None = None) -> None:
    text = texts.contacts(app.shop)
    keyboard = keyboards.contacts(app.shop)
    if event is not None:
        await app.render_event(event, text, keyboard)
    else:
        await app.send(peer_id, text, keyboard)


async def show_about(app: App, *, peer_id: int, event: MessageEvent | None = None) -> None:
    promos = await app.repo.promos(active_only=True)
    text = texts.about(app.shop, promos)
    keyboard = keyboards.info_back()
    if event is not None:
        await app.render_event(event, text, keyboard)
    else:
        await app.send(peer_id, text, keyboard)
