"""Создание заказов и переходы статусов."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from ..repository import Order, OrderItemInput, Repository
from ..utils import (
    normalize_phone,
    parse_iso,
    to_utc_iso,
    utc_now,
    validate_address,
    validate_name,
)
from . import CheckoutError, OrderError, SlotExpiredError, TransitionError
from .cart import CartService
from .pricing import PricingService

logger = logging.getLogger(__name__)

PICKUP = "pickup"
DELIVERY = "delivery"

STATUS_LABELS: dict[str, str] = {
    "new": "🆕 Новый",
    "accepted": "✅ Принят",
    "preparing": "👨‍🍳 Готовится",
    "ready": "🔔 Готов",
    "delivering": "🚚 В доставке",
    "completed": "✔️ Завершён",
    "cancelled": "✖️ Отменён",
}

STATUS_TITLES: dict[str, str] = {
    "new": "Новый",
    "accepted": "Принят",
    "preparing": "Готовится",
    "ready": "Готов",
    "delivering": "В доставке",
    "completed": "Завершён",
    "cancelled": "Отменён",
}

DELIVERY_LABELS = {
    "pickup": "Самовывоз",
    "delivery": "Доставка",
}

PAYMENT_LABELS = {
    "card": "Картой при получении",
    "cash": "Наличными при получении",
}


def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status)


def status_title(status: str) -> str:
    return STATUS_TITLES.get(status, status)


def delivery_label(delivery_type: str) -> str:
    return DELIVERY_LABELS.get(delivery_type, delivery_type)


def payment_label(payment_method: str) -> str:
    return PAYMENT_LABELS.get(payment_method, payment_method)


def allowed_next_statuses(status: str, delivery_type: str) -> list[str]:
    """Допустимые следующие статусы с учётом способа получения."""

    if status == "new":
        return ["accepted", "cancelled"]
    if status == "accepted":
        return ["preparing", "cancelled"]
    if status == "preparing":
        return ["ready", "cancelled"]
    if status == "ready":
        if delivery_type == DELIVERY:
            return ["delivering"]
        return ["completed"]
    if status == "delivering":
        return ["completed"]
    return []


def can_transition(status: str, new_status: str, delivery_type: str) -> bool:
    return new_status in allowed_next_statuses(status, delivery_type)


def customer_can_cancel(status: str) -> bool:
    return status == "new"


class OrderService:
    """Создание заказа из черновика и смена статусов."""

    def __init__(
        self,
        repo: Repository,
        cart: CartService,
        pricing: PricingService,
        *,
        tz: ZoneInfo,
        pickup_ready_minutes: int = 20,
        delivery_ready_minutes: int = 60,
    ) -> None:
        self.repo = repo
        self.cart = cart
        self.pricing = pricing
        self.tz = tz
        self.pickup_ready_minutes = pickup_ready_minutes
        self.delivery_ready_minutes = delivery_ready_minutes

    async def create_from_draft(self, user_id: int, draft: Mapping[str, Any]) -> Order:
        """Пересчитать корзину и создать заказ одной транзакцией."""

        delivery_type = str(draft.get("delivery_type") or "")
        if delivery_type not in (PICKUP, DELIVERY):
            raise CheckoutError("Выберите способ получения заказа.")

        name = str(draft.get("name") or "").strip()
        if not validate_name(name):
            raise CheckoutError("Имя должно быть от 2 до 100 символов и содержать буквы.")
        phone = normalize_phone(str(draft.get("phone") or ""))
        if phone is None:
            raise CheckoutError("Не удалось распознать телефон. Пример: +7 999 123-45-67.")

        address: str | None = None
        if delivery_type == DELIVERY:
            address = str(draft.get("address") or "").strip()
            if not validate_address(address):
                raise CheckoutError("Адрес должен быть не короче 10 символов.")

        payment_method = str(draft.get("payment_method") or "")
        if payment_method not in ("card", "cash"):
            raise CheckoutError("Выберите способ оплаты.")

        comment = str(draft.get("comment") or "").strip() or None
        if comment and len(comment) > 300:
            raise CheckoutError("Комментарий длиннее 300 символов.")

        now = utc_now()
        desired_local = self._desired_at(draft, delivery_type, now)
        view = await self.cart.require_available(user_id)
        subtotal = view.subtotal_rub

        promo_code: str | None = None
        discount = 0
        raw_promo = str(draft.get("promo_code") or "").strip().upper()
        if raw_promo:
            promo = await self.repo.promo(raw_promo)
            result = self.pricing.evaluate_promo(promo, subtotal, today=now.astimezone(self.tz).date())
            if result.valid:
                promo_code = promo.code if promo else raw_promo
                discount = result.discount_rub

        totals = self.pricing.totals(
            subtotal, discount_rub=discount, delivery_type=delivery_type
        )

        items = [
            OrderItemInput(
                product_title=line.product_title,
                variant_title=line.variant_title,
                addons_text=line.addons_text,
                qty=line.qty,
                unit_price_rub=line.current_unit_price_rub,
                line_total_rub=line.line_total_rub,
            )
            for line in view.lines
        ]

        order = await self.repo.create_order(
            user_id=user_id,
            customer_name=name,
            phone=phone,
            delivery_type=delivery_type,
            address=address,
            desired_at=to_utc_iso(desired_local),
            comment=comment,
            promo_code=promo_code,
            subtotal_rub=totals.subtotal_rub,
            discount_rub=totals.discount_rub,
            delivery_fee_rub=totals.delivery_fee_rub,
            total_rub=totals.total_rub,
            payment_method=payment_method,
            items=items,
            cart_item_ids=[line.item_id for line in view.lines],
            local_now=now,
            tz=self.tz,
        )
        await self.repo.upsert_user(user_id, phone=phone)
        return order

    def _desired_at(
        self, draft: Mapping[str, Any], delivery_type: str, now: datetime
    ) -> datetime:
        if draft.get("asap"):
            minutes = (
                self.delivery_ready_minutes
                if delivery_type == DELIVERY
                else self.pickup_ready_minutes
            )
            return now + timedelta(minutes=minutes)
        raw = str(draft.get("desired_at") or "")
        if not raw:
            raise CheckoutError("Выберите время получения.")
        try:
            desired = parse_iso(raw)
        except ValueError as exc:
            raise CheckoutError("Не удалось прочитать выбранное время.") from exc
        if desired <= now:
            raise SlotExpiredError("Это время уже прошло. Выберите другой интервал.")
        return desired

    async def change_status(
        self,
        order_id: int,
        new_status: str,
        *,
        changed_by: int | None,
    ) -> tuple[Order, Order]:
        """Сменить статус с проверкой. Возвращает (старый, новый) снимки."""

        order = await self.repo.order(order_id)
        if order is None:
            raise OrderError("Заказ не найден.")
        if not can_transition(order.status, new_status, order.delivery_type):
            raise TransitionError(
                f"Из статуса «{status_title(order.status)}» нельзя перейти "
                f"в «{status_title(new_status)}»."
            )
        ok = await self.repo.change_status(
            order_id,
            expected_status=order.status,
            new_status=new_status,
            changed_by=changed_by,
        )
        if not ok:
            raise OrderError("Статус уже изменился. Обновите карточку заказа.")
        updated = await self.repo.order(order_id)
        if updated is None:
            raise OrderError("Заказ не найден после обновления.")
        return order, updated

    async def cancel_by_customer(self, order_id: int, user_id: int) -> Order:
        order = await self.repo.order(order_id)
        if order is None or order.user_id != user_id:
            raise OrderError("Заказ не найден.")
        if not customer_can_cancel(order.status):
            raise OrderError(
                f"Заказ уже в статусе «{status_title(order.status)}». "
                "Позвоните нам, чтобы обсудить отмену."
            )
        _, updated = await self.change_status(order_id, "cancelled", changed_by=user_id)
        return updated

    async def asap_label(self, delivery_type: str) -> str:
        minutes = (
            self.delivery_ready_minutes
            if delivery_type == DELIVERY
            else self.pickup_ready_minutes
        )
        return f"примерно {minutes} мин"
