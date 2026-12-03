"""Логика корзины: объединение строк, лимиты, актуальные цены."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Iterable, Sequence

from ..repository import Addon, CartRow, Product, Repository, Variant
from ..utils import MAX_CART_QTY, MAX_LINE_QTY
from . import CartError
from .pricing import line_total, unit_price

logger = logging.getLogger(__name__)


def parse_addon_ids(addons_json: str | None) -> list[int]:
    """Разобрать JSON со списком ID добавок, игнорируя мусор."""

    if not addons_json:
        return []
    try:
        value = json.loads(addons_json)
    except (TypeError, json.JSONDecodeError):
        return []
    if not isinstance(value, list):
        return []
    result: list[int] = []
    for item in value:
        try:
            number = int(item)
        except (TypeError, ValueError):
            continue
        if number > 0 and number not in result:
            result.append(number)
    return sorted(result)


def canonical_addons(addon_ids: Iterable[int]) -> str:
    """Стабильная строка для UNIQUE(user_id, product_id, variant_id, addons_json)."""

    unique = sorted({int(value) for value in addon_ids if int(value) > 0})
    return json.dumps(unique, separators=(",", ":"))


@dataclass(frozen=True)
class CartLine:
    item_id: int
    product_id: int
    variant_id: int | None
    product_title: str
    variant_title: str | None
    addons: tuple[Addon, ...]
    qty: int
    snapshot_unit_price_rub: int
    current_unit_price_rub: int
    available: bool
    unavailable_reason: str | None
    category_slug: str | None
    addons_json: str

    @property
    def line_total_rub(self) -> int:
        return line_total(self.current_unit_price_rub, self.qty)

    @property
    def snapshot_line_total_rub(self) -> int:
        return line_total(self.snapshot_unit_price_rub, self.qty)

    @property
    def addons_text(self) -> str | None:
        if not self.addons:
            return None
        return ", ".join(addon.title for addon in self.addons)

    @property
    def price_changed(self) -> bool:
        return self.available and self.current_unit_price_rub != self.snapshot_unit_price_rub


@dataclass(frozen=True)
class CartView:
    lines: list[CartLine]
    units: int

    @property
    def subtotal_rub(self) -> int:
        return sum(line.line_total_rub for line in self.lines if line.available)

    @property
    def snapshot_subtotal_rub(self) -> int:
        return sum(line.snapshot_line_total_rub for line in self.lines if line.available)

    @property
    def has_unavailable(self) -> bool:
        return any(not line.available for line in self.lines)

    @property
    def price_changes(self) -> list[CartLine]:
        return [line for line in self.lines if line.price_changed]


class CartService:
    """Корзина пользователя и проверка её состояния."""

    def __init__(self, repo: Repository) -> None:
        self.repo = repo

    async def count(self, user_id: int) -> int:
        return await self.repo.cart_units(user_id)

    async def lines(self, user_id: int) -> CartView:
        rows = await self.repo.cart_rows(user_id)
        all_ids: set[int] = set()
        for row in rows:
            all_ids.update(parse_addon_ids(row.addons_json))
        addon_map = {addon.id: addon for addon in await self.repo.addons_by_ids(sorted(all_ids))}

        lines: list[CartLine] = []
        for row in rows:
            addon_ids = parse_addon_ids(row.addons_json)
            selected = [addon_map[addon_id] for addon_id in addon_ids if addon_id in addon_map]
            missing_addons = len(selected) != len(addon_ids)
            inactive_addons = any(not addon.is_active for addon in selected)
            missing_variant = row.variant_id is not None and row.variant_price_rub is None

            if not row.product_active:
                reason = "Товар больше не готовится"
            elif missing_variant:
                reason = "Выбранный размер больше недоступен"
            elif missing_addons:
                reason = "Одна из добавок больше недоступна"
            elif inactive_addons:
                reason = "Одна из добавок отключена"
            else:
                reason = None

            active_addons = [addon for addon in selected if addon.is_active]
            current = unit_price(
                row.base_price_rub,
                variant_price_rub=row.variant_price_rub,
                addon_prices=[addon.price_rub for addon in active_addons],
            )
            lines.append(
                CartLine(
                    item_id=row.id,
                    product_id=row.product_id,
                    variant_id=row.variant_id,
                    product_title=row.product_title,
                    variant_title=row.variant_title,
                    addons=tuple(selected),
                    qty=row.qty,
                    snapshot_unit_price_rub=row.unit_price_rub,
                    current_unit_price_rub=current,
                    available=reason is None,
                    unavailable_reason=reason,
                    category_slug=row.category_slug,
                    addons_json=row.addons_json,
                )
            )
        return CartView(lines=lines, units=sum(line.qty for line in lines))

    async def add(
        self,
        user_id: int,
        product_id: int,
        variant_id: int | None,
        addon_ids: Sequence[int],
        qty: int = 1,
    ) -> int:
        """Добавить позицию, объединив одинаковые строки. Возвращает всего единиц."""

        if qty < 1 or qty > MAX_LINE_QTY:
            raise CartError(f"Можно добавить от 1 до {MAX_LINE_QTY} штук за раз.")

        product = await self.repo.product(product_id)
        if product is None or not product.is_active:
            raise CartError("Этот товар сейчас недоступен.")
        if not product.category_slug:
            raise CartError("Категория товара недоступна.")

        variant = self._pick_variant(product, variant_id)
        addons = self._pick_addons(product, addon_ids)
        addons_json = canonical_addons(addon.id for addon in addons)
        price = unit_price(
            product.price_rub,
            variant_price_rub=variant.price_rub if variant else None,
            addon_prices=[addon.price_rub for addon in addons],
        )

        existing = await self.repo.cart_item(user_id, product_id, variant.id if variant else None, addons_json)
        existing_qty = int(existing["qty"]) if existing is not None else 0
        if existing_qty + qty > MAX_LINE_QTY:
            raise CartError(
                f"Одной позиции может быть не больше {MAX_LINE_QTY} шт. "
                "Уменьшите количество или оформите второй заказ."
            )

        total = await self.repo.cart_units(user_id)
        if total + qty > MAX_CART_QTY:
            raise CartError(
                f"В корзине может быть не больше {MAX_CART_QTY} единиц. "
                "Уберите что-нибудь или оформите заказ."
            )

        await self.repo.upsert_cart_item(
            user_id=user_id,
            product_id=product_id,
            variant_id=variant.id if variant else None,
            addons_json=addons_json,
            qty=qty,
            unit_price_rub=price,
        )
        logger.info(
            "Корзина пользователя %s: добавлен товар %s (variant=%s, addons=%s) x%s",
            user_id,
            product_id,
            variant.id if variant else None,
            addons_json,
            qty,
        )
        return total + qty

    @staticmethod
    def _pick_variant(product: Product, variant_id: int | None) -> Variant | None:
        if not product.variants:
            if variant_id not in (None, 0):
                raise CartError("У этого товара нет выбора размера.")
            return None
        if variant_id in (None, 0):
            return product.default_variant()
        for variant in product.variants:
            if variant.id == variant_id:
                return variant
        raise CartError("Такой размер недоступен. Обновите карточку товара.")

    @staticmethod
    def _pick_addons(product: Product, addon_ids: Sequence[int]) -> list[Addon]:
        allowed = {addon.id: addon for addon in product.addons}
        result: list[Addon] = []
        for addon_id in addon_ids:
            addon = allowed.get(int(addon_id))
            if addon is None:
                raise CartError("Такая добавка недоступна. Обновите карточку товара.")
            if addon not in result:
                result.append(addon)
        return result

    async def change_qty(self, user_id: int, item_id: int, delta: int) -> int:
        row = await self.repo.cart_row(item_id)
        if row is None or row.user_id != user_id:
            raise CartError("Позиция не найдена. Обновите корзину.")
        new_qty = row.qty + delta
        if delta > 0:
            if new_qty > MAX_LINE_QTY:
                raise CartError(f"Одной позиции может быть не больше {MAX_LINE_QTY} шт.")
            total = await self.repo.cart_units(user_id)
            if total + delta > MAX_CART_QTY:
                raise CartError(f"В корзине может быть не больше {MAX_CART_QTY} единиц.")
        if new_qty <= 0:
            await self.repo.delete_cart_item(item_id, user_id)
            return await self.repo.cart_units(user_id)
        await self.repo.update_cart_qty(item_id, new_qty)
        return await self.repo.cart_units(user_id)

    async def remove(self, user_id: int, item_id: int) -> int:
        await self.repo.delete_cart_item(item_id, user_id)
        return await self.repo.cart_units(user_id)

    async def clear(self, user_id: int) -> None:
        await self.repo.clear_cart(user_id)

    async def require_available(self, user_id: int) -> CartView:
        """Корзина, готовая к оформлению, или понятная ошибка."""

        view = await self.lines(user_id)
        if not view.lines:
            raise CartError("Корзина пуста.")
        unavailable = [line for line in view.lines if not line.available]
        if unavailable:
            names = ", ".join(line.product_title for line in unavailable)
            raise CartError(
                f"Некоторые позиции недоступны: {names}. Удалите их из корзины и попробуйте снова."
            )
        return view

    async def sync_prices(self, view: CartView) -> bool:
        """Обновить снимки цен в корзине. True — что-то изменилось."""

        changed = False
        for line in view.price_changes:
            await self.repo.update_cart_price(line.item_id, line.current_unit_price_rub)
            changed = True
            logger.info(
                "Корзина: цена позиции %s обновлена %s -> %s",
                line.item_id,
                line.snapshot_unit_price_rub,
                line.current_unit_price_rub,
            )
        return changed
