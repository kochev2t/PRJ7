"""Импорт демо-меню из `data/menu.json` в SQLite.

Команды:
    python -m vk_bot.seed
    python -m vk_bot.seed --reset --yes
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import aiosqlite
from pydantic import BaseModel, Field, ValidationError, field_validator

from .config import ConfigError, load_settings
from .db import Database, DatabaseError


class VariantSeed(BaseModel):
    title: str
    surcharge_rub: int = 0
    is_default: bool = False

    @field_validator("surcharge_rub")
    @classmethod
    def _non_negative(cls, value: int) -> int:
        if value < 0:
            raise ValueError("Надбавка не может быть отрицательной")
        return value


class ProductSeed(BaseModel):
    slug: str
    title: str
    description: str | None = None
    price_rub: int
    sort_order: int = 0
    is_active: bool = True
    addons: list[str] = Field(default_factory=list)
    variants: list[VariantSeed] = Field(default_factory=list)

    @field_validator("price_rub")
    @classmethod
    def _non_negative(cls, value: int) -> int:
        if value < 0:
            raise ValueError("Цена не может быть отрицательной")
        return value


class CategorySeed(BaseModel):
    slug: str
    title: str
    emoji: str | None = None
    sort_order: int = 0
    is_active: bool = True
    products: list[ProductSeed] = Field(default_factory=list)


class AddonSeed(BaseModel):
    slug: str
    title: str
    price_rub: int
    sort_order: int = 0
    is_active: bool = True

    @field_validator("price_rub")
    @classmethod
    def _non_negative(cls, value: int) -> int:
        if value < 0:
            raise ValueError("Цена добавки не может быть отрицательной")
        return value


class PromoSeed(BaseModel):
    code: str
    discount_percent: int
    min_total_rub: int = 0
    valid_until: str | None = None
    is_active: bool = True

    @field_validator("discount_percent")
    @classmethod
    def _percent(cls, value: int) -> int:
        if not 1 <= value <= 100:
            raise ValueError("Скидка должна быть от 1 до 100%")
        return value

    @field_validator("valid_until")
    @classmethod
    def _valid_date(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("Дата должна быть в формате YYYY-MM-DD") from exc
        return value


class MenuSeed(BaseModel):
    addons: list[AddonSeed] = Field(default_factory=list)
    categories: list[CategorySeed] = Field(default_factory=list)
    promo_codes: list[PromoSeed] = Field(default_factory=list)


def load_menu(path: Path) -> MenuSeed:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"Не удалось прочитать {path}: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Некорректный JSON в {path}: строка {exc.lineno}") from exc
    try:
        menu = MenuSeed.model_validate(data)
    except ValidationError as exc:
        raise ConfigError(f"Ошибка в {path}: {exc}") from exc

    addon_slugs = {addon.slug for addon in menu.addons}
    if len(addon_slugs) != len(menu.addons):
        raise ConfigError("В menu.json повторяются slug добавок")
    for category in menu.categories:
        for product in category.products:
            for slug in product.addons:
                if slug not in addon_slugs:
                    raise ConfigError(
                        f"Товар {product.slug} ссылается на неизвестную добавку {slug}"
                    )
            if sum(1 for variant in product.variants if variant.is_default) > 1:
                raise ConfigError(f"У товара {product.slug} несколько размеров по умолчанию")
    return menu


async def _scalar(conn: aiosqlite.Connection, sql: str, params: tuple[Any, ...] = ()) -> Any:
    async with conn.execute(sql, params) as cursor:
        row = await cursor.fetchone()
    return row[0] if row else None


async def _seed_menu(conn: aiosqlite.Connection, menu: MenuSeed) -> dict[str, int]:
    addon_ids: dict[str, int] = {}
    for addon in menu.addons:
        await conn.execute(
            """
            INSERT INTO addons(slug, title, price_rub, is_active, sort_order)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(slug) DO UPDATE SET
                title = excluded.title,
                price_rub = excluded.price_rub,
                is_active = excluded.is_active,
                sort_order = excluded.sort_order
            """,
            (
                addon.slug,
                addon.title,
                addon.price_rub,
                int(addon.is_active),
                addon.sort_order,
            ),
        )
        addon_ids[addon.slug] = int(
            await _scalar(conn, "SELECT id FROM addons WHERE slug = ?", (addon.slug,))
        )

    products_count = 0
    variants_count = 0
    for category in menu.categories:
        await conn.execute(
            """
            INSERT INTO categories(slug, title, emoji, sort_order, is_active)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(slug) DO UPDATE SET
                title = excluded.title,
                emoji = excluded.emoji,
                sort_order = excluded.sort_order,
                is_active = excluded.is_active
            """,
            (
                category.slug,
                category.title,
                category.emoji,
                category.sort_order,
                int(category.is_active),
            ),
        )
        category_id = int(
            await _scalar(conn, "SELECT id FROM categories WHERE slug = ?", (category.slug,))
        )

        for product in category.products:
            await conn.execute(
                """
                INSERT INTO products(
                    category_id, slug, title, description, price_rub, is_active, sort_order
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(slug) DO UPDATE SET
                    category_id = excluded.category_id,
                    title = excluded.title,
                    description = excluded.description,
                    price_rub = excluded.price_rub,
                    is_active = excluded.is_active,
                    sort_order = excluded.sort_order
                """,
                (
                    category_id,
                    product.slug,
                    product.title,
                    product.description,
                    product.price_rub,
                    int(product.is_active),
                    product.sort_order,
                ),
            )
            product_id = int(
                await _scalar(conn, "SELECT id FROM products WHERE slug = ?", (product.slug,))
            )
            products_count += 1

            for index, variant in enumerate(product.variants):
                price = product.price_rub + variant.surcharge_rub
                await conn.execute(
                    """
                    INSERT INTO variants(
                        product_id, title, price_rub, is_default, sort_order
                    ) VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(product_id, title) DO UPDATE SET
                        price_rub = excluded.price_rub,
                        is_default = excluded.is_default,
                        sort_order = excluded.sort_order
                    """,
                    (
                        product_id,
                        variant.title,
                        price,
                        int(variant.is_default),
                        index * 10,
                    ),
                )
                variants_count += 1

            await conn.execute("DELETE FROM product_addons WHERE product_id = ?", (product_id,))
            for slug in product.addons:
                await conn.execute(
                    "INSERT OR IGNORE INTO product_addons(product_id, addon_id) VALUES (?, ?)",
                    (product_id, addon_ids[slug]),
                )

    for promo in menu.promo_codes:
        await conn.execute(
            """
            INSERT INTO promo_codes(code, discount_percent, min_total_rub, valid_until, is_active)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(code) DO UPDATE SET
                discount_percent = excluded.discount_percent,
                min_total_rub = excluded.min_total_rub,
                valid_until = excluded.valid_until,
                is_active = excluded.is_active
            """,
            (
                promo.code.upper(),
                promo.discount_percent,
                promo.min_total_rub,
                promo.valid_until,
                int(promo.is_active),
            ),
        )

    return {
        "categories": len(menu.categories),
        "products": products_count,
        "variants": variants_count,
        "addons": len(menu.addons),
        "promo_codes": len(menu.promo_codes),
    }


async def seed_database(db: Database, menu_path: Path, *, reset: bool = False) -> dict[str, int]:
    """Импортировать/обновить меню. При reset сначала очищаются все данные."""

    menu = load_menu(menu_path)
    await db.init()
    async with db.transaction() as conn:
        if reset:
            for table in (
                "order_status_history",
                "order_items",
                "orders",
                "cart_items",
                "product_addons",
                "variants",
                "products",
                "categories",
                "addons",
                "promo_codes",
                "users",
            ):
                await conn.execute(f"DELETE FROM {table}")  # noqa: S608 - имена из белого списка
        counts = await _seed_menu(conn, menu)
    return counts


async def _run(args: argparse.Namespace) -> int:
    settings = load_settings(require_token=False)
    db = Database(settings.db_path, settings.schema_path)

    if args.reset and not args.yes:
        answer = input(
            "Будут удалены заказы, корзины и пользователи. Введите «yes» для продолжения: "
        ).strip().lower()
        if answer not in ("yes", "y", "да"):
            print("Отменено.")
            return 1

    counts = await seed_database(db, settings.menu_path, reset=args.reset)
    action = "пересоздано" if args.reset else "обновлено"
    print(
        f"Меню {action}: категорий — {counts['categories']}, "
        f"товаров — {counts['products']}, размеров — {counts['variants']}, "
        f"добавок — {counts['addons']}, промокодов — {counts['promo_codes']}."
    )
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Импорт демо-меню кофейни «Зерно»")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="удалить заказы, корзины и пользователей перед импортом",
    )
    parser.add_argument("--yes", action="store_true", help="не спрашивать подтверждение")
    args = parser.parse_args()

    try:
        code = asyncio.run(_run(args))
    except (ConfigError, DatabaseError) as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        code = 1
    except KeyboardInterrupt:
        print("\nОстановлено.", file=sys.stderr)
        code = 130
    raise SystemExit(code)


if __name__ == "__main__":
    main()
