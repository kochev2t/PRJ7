"""SQL-запросы и маппинг строк SQLite в dataclass'ы.

Здесь нет бизнес-логики: только доступ к данным.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Sequence
from zoneinfo import ZoneInfo

import aiosqlite

from .db import Database
from .utils import format_order_code, random_order_seq, utc_now_iso

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Category:
    id: int
    slug: str
    title: str
    emoji: str | None
    sort_order: int
    is_active: bool = True


@dataclass(frozen=True)
class Addon:
    id: int
    slug: str
    title: str
    price_rub: int
    is_active: bool = True
    sort_order: int = 0


@dataclass(frozen=True)
class Variant:
    id: int
    product_id: int
    title: str
    price_rub: int
    is_default: bool
    sort_order: int


@dataclass(frozen=True)
class ProductSummary:
    id: int
    slug: str
    title: str
    description: str | None
    price_rub: int
    min_price_rub: int
    sort_order: int


@dataclass(frozen=True)
class Product:
    id: int
    category_id: int
    category_slug: str
    category_title: str
    slug: str
    title: str
    description: str | None
    price_rub: int
    image_url: str | None
    is_active: bool
    sort_order: int
    variants: tuple[Variant, ...] = field(default_factory=tuple)
    addons: tuple[Addon, ...] = field(default_factory=tuple)

    @property
    def min_price_rub(self) -> int:
        if not self.variants:
            return self.price_rub
        return min(variant.price_rub for variant in self.variants)

    def default_variant(self) -> Variant | None:
        if not self.variants:
            return None
        for variant in self.variants:
            if variant.is_default:
                return variant
        return self.variants[0]


@dataclass(frozen=True)
class CartRow:
    id: int
    user_id: int
    product_id: int
    variant_id: int | None
    addons_json: str
    qty: int
    unit_price_rub: int
    created_at: str
    product_title: str
    product_active: bool
    base_price_rub: int
    variant_title: str | None
    variant_price_rub: int | None
    category_slug: str | None


@dataclass(frozen=True)
class PromoCode:
    id: int
    code: str
    discount_percent: int
    min_total_rub: int
    valid_until: str | None
    is_active: bool


@dataclass(frozen=True)
class OrderItemInput:
    product_title: str
    variant_title: str | None
    addons_text: str | None
    qty: int
    unit_price_rub: int
    line_total_rub: int


@dataclass(frozen=True)
class OrderItem:
    id: int
    order_id: int
    product_title: str
    variant_title: str | None
    addons_text: str | None
    qty: int
    unit_price_rub: int
    line_total_rub: int


@dataclass(frozen=True)
class Order:
    id: int
    code: str
    user_id: int
    customer_name: str
    phone: str
    delivery_type: str
    address: str | None
    desired_at: str
    comment: str | None
    promo_code: str | None
    subtotal_rub: int
    discount_rub: int
    delivery_fee_rub: int
    total_rub: int
    payment_method: str
    status: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class StatusHistory:
    id: int
    order_id: int
    old_status: str | None
    new_status: str
    changed_by: int | None
    created_at: str


@dataclass(frozen=True)
class OrderStats:
    new_count: int
    today_count: int
    completed_count: int
    revenue_rub: int
    average_check_rub: int


@dataclass(frozen=True)
class User:
    vk_id: int
    first_name: str | None
    last_name: str | None
    phone: str | None
    created_at: str
    updated_at: str


def _bool(value: Any) -> bool:
    return bool(int(value))


def _category(row: aiosqlite.Row) -> Category:
    return Category(
        id=int(row["id"]),
        slug=str(row["slug"]),
        title=str(row["title"]),
        emoji=row["emoji"],
        sort_order=int(row["sort_order"]),
        is_active=_bool(row["is_active"]),
    )


def _variant(row: aiosqlite.Row) -> Variant:
    return Variant(
        id=int(row["id"]),
        product_id=int(row["product_id"]),
        title=str(row["title"]),
        price_rub=int(row["price_rub"]),
        is_default=_bool(row["is_default"]),
        sort_order=int(row["sort_order"]),
    )


def _addon(row: aiosqlite.Row) -> Addon:
    return Addon(
        id=int(row["id"]),
        slug=str(row["slug"]),
        title=str(row["title"]),
        price_rub=int(row["price_rub"]),
        is_active=_bool(row["is_active"]),
        sort_order=int(row["sort_order"]),
    )


def _order(row: aiosqlite.Row) -> Order:
    return Order(
        id=int(row["id"]),
        code=str(row["code"]),
        user_id=int(row["user_id"]),
        customer_name=str(row["customer_name"]),
        phone=str(row["phone"]),
        delivery_type=str(row["delivery_type"]),
        address=row["address"],
        desired_at=str(row["desired_at"]),
        comment=row["comment"],
        promo_code=row["promo_code"],
        subtotal_rub=int(row["subtotal_rub"]),
        discount_rub=int(row["discount_rub"]),
        delivery_fee_rub=int(row["delivery_fee_rub"]),
        total_rub=int(row["total_rub"]),
        payment_method=str(row["payment_method"]),
        status=str(row["status"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _order_item(row: aiosqlite.Row) -> OrderItem:
    return OrderItem(
        id=int(row["id"]),
        order_id=int(row["order_id"]),
        product_title=str(row["product_title"]),
        variant_title=row["variant_title"],
        addons_text=row["addons_text"],
        qty=int(row["qty"]),
        unit_price_rub=int(row["unit_price_rub"]),
        line_total_rub=int(row["line_total_rub"]),
    )


def _cart_row(row: aiosqlite.Row) -> CartRow:
    return CartRow(
        id=int(row["id"]),
        user_id=int(row["user_id"]),
        product_id=int(row["product_id"]),
        variant_id=row["variant_id"],
        addons_json=str(row["addons_json"]),
        qty=int(row["qty"]),
        unit_price_rub=int(row["unit_price_rub"]),
        created_at=str(row["created_at"]),
        product_title=str(row["product_title"]),
        product_active=_bool(row["product_active"]),
        base_price_rub=int(row["base_price_rub"]),
        variant_title=row["variant_title"],
        variant_price_rub=row["variant_price_rub"],
        category_slug=row["category_slug"],
    )


def _promo(row: aiosqlite.Row) -> PromoCode:
    return PromoCode(
        id=int(row["id"]),
        code=str(row["code"]),
        discount_percent=int(row["discount_percent"]),
        min_total_rub=int(row["min_total_rub"]),
        valid_until=row["valid_until"],
        is_active=_bool(row["is_active"]),
    )


class Repository:
    """Набор запросов к локальной SQLite."""

    def __init__(self, db: Database) -> None:
        self.db = db

    # ---------- Каталог ----------

    async def count_categories(self) -> int:
        row = await self.db.fetchone("SELECT COUNT(*) AS n FROM categories")
        return int(row["n"]) if row else 0

    async def categories(self, *, active_only: bool = True) -> list[Category]:
        where = "WHERE is_active = 1" if active_only else ""
        rows = await self.db.fetchall(
            f"SELECT * FROM categories {where} ORDER BY sort_order, id"  # noqa: S608 - фрагмент статичен
        )
        return [_category(row) for row in rows]

    async def category_by_slug(self, slug: str) -> Category | None:
        row = await self.db.fetchone(
            "SELECT * FROM categories WHERE slug = ? AND is_active = 1", (slug,)
        )
        return _category(row) if row else None

    async def category_by_id(self, category_id: int) -> Category | None:
        row = await self.db.fetchone(
            "SELECT * FROM categories WHERE id = ? AND is_active = 1", (category_id,)
        )
        return _category(row) if row else None

    async def category_by_title(self, title: str) -> Category | None:
        row = await self.db.fetchone(
            "SELECT * FROM categories WHERE title = ? COLLATE NOCASE AND is_active = 1",
            (title.strip(),),
        )
        return _category(row) if row else None

    async def all_product_summaries(self) -> list[tuple[Category, ProductSummary]]:
        """Активные товары в порядке категорий и меню — для прайс-листа."""

        rows = await self.db.fetchall(
            """
            SELECT c.id AS category_id, c.slug AS category_slug,
                   c.title AS category_title, c.emoji AS category_emoji,
                   c.sort_order AS category_sort,
                   p.id, p.slug, p.title, p.description, p.price_rub, p.sort_order,
                   COALESCE(MIN(v.price_rub), p.price_rub) AS min_price_rub
            FROM categories c
            JOIN products p ON p.category_id = c.id
            LEFT JOIN variants v ON v.product_id = p.id
            WHERE c.is_active = 1 AND p.is_active = 1
            GROUP BY p.id
            ORDER BY c.sort_order, c.id, p.sort_order, p.id
            """
        )
        result: list[tuple[Category, ProductSummary]] = []
        for row in rows:
            category = Category(
                id=int(row["category_id"]),
                slug=str(row["category_slug"]),
                title=str(row["category_title"]),
                emoji=row["category_emoji"],
                sort_order=int(row["category_sort"]),
                is_active=True,
            )
            product = ProductSummary(
                id=int(row["id"]),
                slug=str(row["slug"]),
                title=str(row["title"]),
                description=row["description"],
                price_rub=int(row["price_rub"]),
                min_price_rub=int(row["min_price_rub"]),
                sort_order=int(row["sort_order"]),
            )
            result.append((category, product))
        return result

    async def product_summaries(self, category_id: int) -> list[ProductSummary]:
        rows = await self.db.fetchall(
            """
            SELECT p.id, p.slug, p.title, p.description, p.price_rub, p.sort_order,
                   COALESCE(MIN(v.price_rub), p.price_rub) AS min_price_rub
            FROM products p
            LEFT JOIN variants v ON v.product_id = p.id
            WHERE p.category_id = ? AND p.is_active = 1
            GROUP BY p.id
            ORDER BY p.sort_order, p.id
            """,
            (category_id,),
        )
        return [
            ProductSummary(
                id=int(row["id"]),
                slug=str(row["slug"]),
                title=str(row["title"]),
                description=row["description"],
                price_rub=int(row["price_rub"]),
                min_price_rub=int(row["min_price_rub"]),
                sort_order=int(row["sort_order"]),
            )
            for row in rows
        ]

    async def product(self, product_id: int) -> Product | None:
        row = await self.db.fetchone(
            """
            SELECT p.*, c.slug AS category_slug, c.title AS category_title
            FROM products p
            JOIN categories c ON c.id = p.category_id
            WHERE p.id = ?
            """,
            (product_id,),
        )
        if row is None:
            return None
        variants = await self.variants_for_product(product_id)
        addons = await self.addons_for_product(product_id)
        return Product(
            id=int(row["id"]),
            category_id=int(row["category_id"]),
            category_slug=str(row["category_slug"]),
            category_title=str(row["category_title"]),
            slug=str(row["slug"]),
            title=str(row["title"]),
            description=row["description"],
            price_rub=int(row["price_rub"]),
            image_url=row["image_url"],
            is_active=_bool(row["is_active"]),
            sort_order=int(row["sort_order"]),
            variants=tuple(variants),
            addons=tuple(addons),
        )

    async def variants_for_product(self, product_id: int) -> list[Variant]:
        rows = await self.db.fetchall(
            "SELECT * FROM variants WHERE product_id = ? ORDER BY sort_order, id", (product_id,)
        )
        return [_variant(row) for row in rows]

    async def addons_for_product(self, product_id: int) -> list[Addon]:
        rows = await self.db.fetchall(
            """
            SELECT a.* FROM addons a
            JOIN product_addons pa ON pa.addon_id = a.id
            WHERE pa.product_id = ? AND a.is_active = 1
            ORDER BY a.sort_order, a.id
            """,
            (product_id,),
        )
        return [_addon(row) for row in rows]

    async def addons_by_ids(self, addon_ids: Sequence[int]) -> list[Addon]:
        """Все добавки по ID, включая выключенные (для проверки корзины)."""

        if not addon_ids:
            return []
        placeholders = ",".join("?" for _ in addon_ids)
        rows = await self.db.fetchall(
            f"SELECT * FROM addons WHERE id IN ({placeholders}) ORDER BY sort_order, id",  # noqa: S608
            tuple(addon_ids),
        )
        return [_addon(row) for row in rows]

    async def promo(self, code: str) -> PromoCode | None:
        row = await self.db.fetchone(
            "SELECT * FROM promo_codes WHERE UPPER(code) = UPPER(?)", (code.strip(),)
        )
        return _promo(row) if row else None

    async def promos(self, *, active_only: bool = False) -> list[PromoCode]:
        where = "WHERE is_active = 1" if active_only else ""
        rows = await self.db.fetchall(
            f"SELECT * FROM promo_codes {where} ORDER BY code"  # noqa: S608
        )
        return [_promo(row) for row in rows]

    # ---------- Пользователи ----------

    async def upsert_user(
        self,
        vk_id: int,
        *,
        first_name: str | None = None,
        last_name: str | None = None,
        phone: str | None = None,
    ) -> None:
        now = utc_now_iso()
        await self.db.execute(
            """
            INSERT INTO users(vk_id, first_name, last_name, phone, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(vk_id) DO UPDATE SET
                first_name = COALESCE(excluded.first_name, users.first_name),
                last_name = COALESCE(excluded.last_name, users.last_name),
                phone = COALESCE(excluded.phone, users.phone),
                updated_at = excluded.updated_at
            """,
            (vk_id, first_name, last_name, phone, now, now),
        )

    async def user(self, vk_id: int) -> User | None:
        row = await self.db.fetchone("SELECT * FROM users WHERE vk_id = ?", (vk_id,))
        if row is None:
            return None
        return User(
            vk_id=int(row["vk_id"]),
            first_name=row["first_name"],
            last_name=row["last_name"],
            phone=row["phone"],
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    async def user_phone(self, vk_id: int) -> str | None:
        row = await self.db.fetchone("SELECT phone FROM users WHERE vk_id = ?", (vk_id,))
        return row["phone"] if row else None

    # ---------- Корзина ----------

    async def cart_item(
        self,
        user_id: int,
        product_id: int,
        variant_id: int | None,
        addons_json: str,
    ) -> aiosqlite.Row | None:
        return await self.db.fetchone(
            """
            SELECT * FROM cart_items
            WHERE user_id = ? AND product_id = ? AND variant_id IS ? AND addons_json = ?
            """,
            (user_id, product_id, variant_id, addons_json),
        )

    async def cart_units(self, user_id: int) -> int:
        row = await self.db.fetchone(
            "SELECT COALESCE(SUM(qty), 0) AS total FROM cart_items WHERE user_id = ?", (user_id,)
        )
        return int(row["total"]) if row else 0

    async def upsert_cart_item(
        self,
        user_id: int,
        product_id: int,
        variant_id: int | None,
        addons_json: str,
        qty: int,
        unit_price_rub: int,
    ) -> None:
        existing = await self.cart_item(user_id, product_id, variant_id, addons_json)
        if existing is not None:
            await self.db.execute(
                "UPDATE cart_items SET qty = qty + ?, unit_price_rub = ? WHERE id = ?",
                (qty, unit_price_rub, int(existing["id"])),
            )
            return
        await self.db.execute(
            """
            INSERT INTO cart_items(
                user_id, product_id, variant_id, addons_json, qty, unit_price_rub, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                product_id,
                variant_id,
                addons_json,
                qty,
                unit_price_rub,
                utc_now_iso(),
            ),
        )

    async def cart_row(self, item_id: int) -> CartRow | None:
        rows = await self.db.fetchall(
            self._cart_select("WHERE ci.id = ?"),  # noqa: S608
            (item_id,),
        )
        return _cart_row(rows[0]) if rows else None

    async def cart_rows(self, user_id: int) -> list[CartRow]:
        rows = await self.db.fetchall(
            self._cart_select("WHERE ci.user_id = ? ORDER BY ci.id"),  # noqa: S608
            (user_id,),
        )
        return [_cart_row(row) for row in rows]

    @staticmethod
    def _cart_select(tail: str) -> str:
        return f"""
            SELECT ci.*, p.title AS product_title, p.is_active AS product_active,
                   p.price_rub AS base_price_rub, p.image_url,
                   v.title AS variant_title, v.price_rub AS variant_price_rub,
                   c.slug AS category_slug
            FROM cart_items ci
            JOIN products p ON p.id = ci.product_id
            JOIN categories c ON c.id = p.category_id
            LEFT JOIN variants v ON v.id = ci.variant_id
            {tail}
        """  # noqa: S608 - tail задаётся только внутри репозитория

    async def update_cart_qty(self, item_id: int, qty: int) -> None:
        await self.db.execute("UPDATE cart_items SET qty = ? WHERE id = ?", (qty, item_id))

    async def update_cart_price(self, item_id: int, unit_price_rub: int) -> None:
        await self.db.execute(
            "UPDATE cart_items SET unit_price_rub = ? WHERE id = ?", (unit_price_rub, item_id)
        )

    async def delete_cart_item(self, item_id: int, user_id: int) -> None:
        await self.db.execute(
            "DELETE FROM cart_items WHERE id = ? AND user_id = ?", (item_id, user_id)
        )

    async def clear_cart(self, user_id: int) -> None:
        await self.db.execute("DELETE FROM cart_items WHERE user_id = ?", (user_id,))

    # ---------- Заказы ----------

    async def create_order(
        self,
        *,
        user_id: int,
        customer_name: str,
        phone: str,
        delivery_type: str,
        address: str | None,
        desired_at: str,
        comment: str | None,
        promo_code: str | None,
        subtotal_rub: int,
        discount_rub: int,
        delivery_fee_rub: int,
        total_rub: int,
        payment_method: str,
        items: Sequence[OrderItemInput],
        cart_item_ids: Sequence[int],
        local_now: datetime,
        tz: ZoneInfo,
    ) -> Order:
        """Создать заказ, позиции, историю и очистить корзину одной транзакцией."""

        created_at = utc_now_iso()
        async with self.db.transaction() as conn:
            code = ""
            for _ in range(25):
                candidate = format_order_code(local_now.astimezone(tz), random_order_seq())
                async with conn.execute("SELECT 1 FROM orders WHERE code = ?", (candidate,)) as cur:
                    if await cur.fetchone() is None:
                        code = candidate
                        break
            if not code:
                raise RuntimeError("Не удалось сгенерировать уникальный код заказа")

            cursor = await conn.execute(
                """
                INSERT INTO orders(
                    code, user_id, customer_name, phone, delivery_type, address,
                    desired_at, comment, promo_code, subtotal_rub, discount_rub,
                    delivery_fee_rub, total_rub, payment_method, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?)
                """,
                (
                    code,
                    user_id,
                    customer_name,
                    phone,
                    delivery_type,
                    address,
                    desired_at,
                    comment,
                    promo_code,
                    subtotal_rub,
                    discount_rub,
                    delivery_fee_rub,
                    total_rub,
                    payment_method,
                    created_at,
                    created_at,
                ),
            )
            order_id = int(cursor.lastrowid)
            await cursor.close()

            await conn.executemany(
                """
                INSERT INTO order_items(
                    order_id, product_title, variant_title, addons_text,
                    qty, unit_price_rub, line_total_rub
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        order_id,
                        item.product_title,
                        item.variant_title,
                        item.addons_text,
                        item.qty,
                        item.unit_price_rub,
                        item.line_total_rub,
                    )
                    for item in items
                ],
            )
            await conn.execute(
                """
                INSERT INTO order_status_history(order_id, old_status, new_status, changed_by, created_at)
                VALUES (?, NULL, 'new', ?, ?)
                """,
                (order_id, user_id, created_at),
            )
            if cart_item_ids:
                placeholders = ",".join("?" for _ in cart_item_ids)
                await conn.execute(
                    f"DELETE FROM cart_items WHERE user_id = ? AND id IN ({placeholders})",  # noqa: S608
                    (user_id, *cart_item_ids),
                )

        logger.info("Создан заказ %s для пользователя %s", code, user_id)
        return Order(
            id=order_id,
            code=code,
            user_id=user_id,
            customer_name=customer_name,
            phone=phone,
            delivery_type=delivery_type,
            address=address,
            desired_at=desired_at,
            comment=comment,
            promo_code=promo_code,
            subtotal_rub=subtotal_rub,
            discount_rub=discount_rub,
            delivery_fee_rub=delivery_fee_rub,
            total_rub=total_rub,
            payment_method=payment_method,
            status="new",
            created_at=created_at,
            updated_at=created_at,
        )

    async def order(self, order_id: int) -> Order | None:
        row = await self.db.fetchone("SELECT * FROM orders WHERE id = ?", (order_id,))
        return _order(row) if row else None

    async def order_by_code(self, code: str) -> Order | None:
        row = await self.db.fetchone(
            "SELECT * FROM orders WHERE UPPER(code) = UPPER(?)", (code.strip(),)
        )
        return _order(row) if row else None

    async def user_orders(self, user_id: int, limit: int = 5) -> list[Order]:
        rows = await self.db.fetchall(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC, id DESC LIMIT ?",
            (user_id, limit),
        )
        return [_order(row) for row in rows]

    async def orders_by_status(
        self, status: str, *, limit: int = 5, offset: int = 0
    ) -> list[Order]:
        rows = await self.db.fetchall(
            """
            SELECT * FROM orders WHERE status = ?
            ORDER BY created_at ASC, id ASC LIMIT ? OFFSET ?
            """,
            (status, limit, offset),
        )
        return [_order(row) for row in rows]

    async def count_orders_by_status(self, status: str) -> int:
        row = await self.db.fetchone(
            "SELECT COUNT(*) AS n FROM orders WHERE status = ?", (status,)
        )
        return int(row["n"]) if row else 0

    async def order_items(self, order_id: int) -> list[OrderItem]:
        rows = await self.db.fetchall(
            "SELECT * FROM order_items WHERE order_id = ? ORDER BY id", (order_id,)
        )
        return [_order_item(row) for row in rows]

    async def status_history(self, order_id: int) -> list[StatusHistory]:
        rows = await self.db.fetchall(
            "SELECT * FROM order_status_history WHERE order_id = ? ORDER BY id", (order_id,)
        )
        return [
            StatusHistory(
                id=int(row["id"]),
                order_id=int(row["order_id"]),
                old_status=row["old_status"],
                new_status=str(row["new_status"]),
                changed_by=row["changed_by"],
                created_at=str(row["created_at"]),
            )
            for row in rows
        ]

    async def change_status(
        self,
        order_id: int,
        *,
        expected_status: str,
        new_status: str,
        changed_by: int | None,
    ) -> bool:
        """Атомарно сменить статус и записать историю. False — статус уже другой."""

        now = utc_now_iso()
        async with self.db.transaction() as conn:
            cursor = await conn.execute(
                "UPDATE orders SET status = ?, updated_at = ? WHERE id = ? AND status = ?",
                (new_status, now, order_id, expected_status),
            )
            if cursor.rowcount == 0:
                await cursor.close()
                return False
            await cursor.close()
            await conn.execute(
                """
                INSERT INTO order_status_history(order_id, old_status, new_status, changed_by, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (order_id, expected_status, new_status, changed_by, now),
            )
        logger.info("Заказ %s: статус %s -> %s", order_id, expected_status, new_status)
        return True

    async def stats(self, *, today_start: str, today_end: str) -> OrderStats:
        new_row = await self.db.fetchone(
            "SELECT COUNT(*) AS n FROM orders WHERE status = 'new'"
        )
        today_row = await self.db.fetchone(
            "SELECT COUNT(*) AS n FROM orders WHERE created_at >= ? AND created_at < ?",
            (today_start, today_end),
        )
        done_row = await self.db.fetchone(
            """
            SELECT COUNT(*) AS n, COALESCE(SUM(total_rub), 0) AS revenue
            FROM orders WHERE status = 'completed'
            """
        )
        completed = int(done_row["n"]) if done_row else 0
        revenue = int(done_row["revenue"]) if done_row else 0
        average = (revenue + completed // 2) // completed if completed else 0
        return OrderStats(
            new_count=int(new_row["n"]) if new_row else 0,
            today_count=int(today_row["n"]) if today_row else 0,
            completed_count=completed,
            revenue_rub=revenue,
            average_check_rub=average,
        )
