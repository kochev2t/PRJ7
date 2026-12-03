"""Общий контекст приложения, доступный handlers'ам."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

from vkbottle import VKAPIError
from vkbottle.bot import MessageEvent

from . import keyboards, texts
from .config import Settings, ShopInfo
from .db import Database
from .repository import Repository
from .services.cart import CartService
from .services.orders import OrderService, allowed_next_statuses
from .services.pricing import PricingService
from .services.slots import SlotService
from .utils import new_random_id

logger = logging.getLogger(__name__)


@dataclass
class ProductDraft:
    product_id: int
    variant_id: int | None = None
    addon_ids: list[int] = field(default_factory=list)


class App:
    """Зависимости, состояние черновиков и безопасная отправка сообщений."""

    def __init__(
        self,
        *,
        settings: Settings,
        shop: ShopInfo,
        db: Database,
        repo: Repository,
        cart: CartService,
        pricing: PricingService,
        slots: SlotService,
        orders: OrderService,
    ) -> None:
        self.settings = settings
        self.shop = shop
        self.db = db
        self.repo = repo
        self.cart = cart
        self.pricing = pricing
        self.slots = slots
        self.orders = orders
        self.bot: Any = None
        self.product_drafts: dict[int, ProductDraft] = {}
        self._locks: dict[int, asyncio.Lock] = {}

    def lock_for(self, user_id: int) -> asyncio.Lock:
        lock = self._locks.get(user_id)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[user_id] = lock
        return lock

    def is_admin(self, user_id: int) -> bool:
        return user_id in self.settings.admin_ids

    # ---------- Состояние ----------

    async def state(self, peer_id: int):  # type: ignore[no-untyped-def]
        return await self.bot.state_dispenser.get(peer_id)

    async def set_state(self, peer_id: int, state: Any, payload: dict[str, Any]) -> None:
        await self.bot.state_dispenser.set(peer_id, state, **payload)

    async def clear_state(self, peer_id: int) -> None:
        await self.bot.state_dispenser.delete(peer_id)

    # ---------- Отправка ----------

    async def send(self, peer_id: int, text: str, keyboard: str | None = None) -> None:
        await self.bot.api.messages.send(
            peer_id=peer_id,
            message=text,
            keyboard=keyboard,
            random_id=new_random_id(),
        )

    async def render_event(
        self,
        event: MessageEvent,
        text: str,
        keyboard: str | None = None,
    ) -> None:
        """Отредактировать сообщение с кнопками, иначе отправить новое."""

        try:
            await event.edit_message(text, keyboard=keyboard)
        except VKAPIError as exc:
            logger.debug("Не удалось отредактировать сообщение, отправляю новое: %s", exc.code)
            await self.send(event.peer_id, text, keyboard)

    async def answer_event(self, event: MessageEvent, snackbar: str | None = None) -> None:
        """Обязательный ответ на callback, чтобы не крутились часики."""

        try:
            if snackbar:
                await event.show_snackbar(texts.clip(snackbar, 300))
            else:
                await event.send_empty_answer()
        except VKAPIError as exc:
            logger.debug("Не удалось ответить на callback: %s", exc.code)

    # ---------- Уведомления ----------

    async def notify_admins_new_order(self, order) -> None:  # type: ignore[no-untyped-def]
        if not self.settings.admin_ids:
            return
        items = await self.repo.order_items(order.id)
        text = texts.admin_order_notification(order, items, self.settings.tzinfo)
        keyboard = keyboards.admin_order(
            order, allowed_next_statuses(order.status, order.delivery_type)
        )
        for admin_id in self.settings.admin_ids:
            try:
                await self.send(admin_id, text, keyboard)
            except Exception:
                logger.warning(
                    "Не удалось уведомить админа %s о заказе %s", admin_id, order.code
                )

    async def notify_user(self, user_id: int, text: str, keyboard: str | None = None) -> bool:
        try:
            await self.send(user_id, text, keyboard)
            return True
        except Exception:
            logger.warning("Не удалось отправить сообщение пользователю %s", user_id)
            return False
