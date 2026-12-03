"""Расчёт цен, скидок и доставки. Только целые рубли."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Iterable, Sequence

from ..repository import Addon, PromoCode
from ..utils import format_money


def unit_price(
    base_price_rub: int,
    *,
    variant_price_rub: int | None = None,
    addon_prices: Iterable[int] = (),
) -> int:
    """Цена единицы: вариант (или база) + сумма добавок."""

    base = variant_price_rub if variant_price_rub is not None else base_price_rub
    price = int(base) + sum(int(value) for value in addon_prices)
    return max(0, price)


def line_total(unit_price_rub: int, qty: int) -> int:
    return max(0, int(unit_price_rub)) * max(0, int(qty))


def subtotal(lines: Iterable[tuple[int, int]]) -> int:
    """Сумма товаров по парам (цена, количество)."""

    return sum(line_total(price, qty) for price, qty in lines)


def percent_discount(amount_rub: int, percent: int) -> int:
    """Скидка с округлением половины вверх (ROUND_HALF_UP)."""

    if amount_rub <= 0 or percent <= 0:
        return 0
    value = Decimal(amount_rub) * Decimal(percent) / Decimal(100)
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def delivery_fee(
    subtotal_rub: int,
    delivery_type: str,
    *,
    fee_rub: int = 150,
    free_from_rub: int = 800,
) -> int:
    """Стоимость доставки: 0 для самовывоза и от порога."""

    if delivery_type != "delivery":
        return 0
    if free_from_rub > 0 and subtotal_rub >= free_from_rub:
        return 0
    return max(0, fee_rub)


def missing_until_free_delivery(
    subtotal_rub: int,
    *,
    free_from_rub: int = 800,
) -> int:
    return max(0, free_from_rub - subtotal_rub)


def order_total(subtotal_rub: int, discount_rub: int, delivery_fee_rub: int) -> int:
    """Итог = товары − скидка + доставка, не меньше нуля."""

    return max(0, subtotal_rub - min(discount_rub, subtotal_rub) + delivery_fee_rub)


def addons_price(addons: Sequence[Addon]) -> int:
    return sum(addon.price_rub for addon in addons)


@dataclass(frozen=True)
class PromoResult:
    """Результат проверки промокода."""

    valid: bool
    discount_rub: int
    message: str
    code: str | None = None


def evaluate_promo(
    promo: PromoCode | None,
    subtotal_rub: int,
    *,
    today: date,
) -> PromoResult:
    """Проверить промокод и посчитать скидку от суммы товаров."""

    if promo is None:
        return PromoResult(False, 0, "Промокод не найден. Проверьте написание.")
    if not promo.is_active:
        return PromoResult(False, 0, "Этот промокод больше не действует.", promo.code)
    if promo.valid_until:
        try:
            valid_until = date.fromisoformat(promo.valid_until[:10])
        except ValueError:
            valid_until = None
        if valid_until is not None and today > valid_until:
            return PromoResult(False, 0, "Срок действия промокода истёк.", promo.code)
    if subtotal_rub < promo.min_total_rub:
        need = promo.min_total_rub - subtotal_rub
        return PromoResult(
            False,
            0,
            f"Промокод действует от {format_money(promo.min_total_rub)}. "
            f"Добавьте ещё {format_money(need)}.",
            promo.code,
        )
    discount = min(percent_discount(subtotal_rub, promo.discount_percent), subtotal_rub)
    if discount <= 0:
        return PromoResult(False, 0, "По этому промокоду нечего скидывать.", promo.code)
    return PromoResult(
        True,
        discount,
        f"Промокод {promo.code}: скидка {promo.discount_percent}% — {format_money(discount)}.",
        promo.code,
    )


@dataclass(frozen=True)
class Totals:
    subtotal_rub: int
    discount_rub: int
    delivery_fee_rub: int
    total_rub: int


class PricingService:
    """Расчёты с учётом бизнес-настроек."""

    def __init__(
        self,
        *,
        delivery_fee_rub: int = 150,
        free_delivery_from_rub: int = 800,
    ) -> None:
        self.delivery_fee_rub = delivery_fee_rub
        self.free_delivery_from_rub = free_delivery_from_rub

    def delivery_fee(self, subtotal_rub: int, delivery_type: str) -> int:
        return delivery_fee(
            subtotal_rub,
            delivery_type,
            fee_rub=self.delivery_fee_rub,
            free_from_rub=self.free_delivery_from_rub,
        )

    def missing_until_free(self, subtotal_rub: int) -> int:
        return missing_until_free_delivery(
            subtotal_rub, free_from_rub=self.free_delivery_from_rub
        )

    def evaluate_promo(
        self, promo: PromoCode | None, subtotal_rub: int, *, today: date
    ) -> PromoResult:
        return evaluate_promo(promo, subtotal_rub, today=today)

    def totals(
        self,
        subtotal_rub: int,
        *,
        discount_rub: int = 0,
        delivery_type: str = "pickup",
    ) -> Totals:
        fee = self.delivery_fee(subtotal_rub, delivery_type)
        discount = max(0, min(discount_rub, subtotal_rub))
        return Totals(
            subtotal_rub=subtotal_rub,
            discount_rub=discount,
            delivery_fee_rub=fee,
            total_rub=order_total(subtotal_rub, discount, fee),
        )
