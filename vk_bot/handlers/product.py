"""Карточка товара: размеры, добавки, добавление в корзину."""

from __future__ import annotations

import logging

from vkbottle.bot import MessageEvent

from .. import keyboards, texts
from ..app import App, ProductDraft
from ..repository import Product
from ..services import CartError
from ..services.pricing import unit_price
from ..utils import format_money

logger = logging.getLogger(__name__)


def _draft_for(app: App, user_id: int, product: Product) -> ProductDraft:
    variants = {variant.id: variant for variant in product.variants}
    addons = {addon.id for addon in product.addons}
    draft = app.product_drafts.get(user_id)

    if draft is None or draft.product_id != product.id:
        default = product.default_variant()
        draft = ProductDraft(product_id=product.id, variant_id=default.id if default else None)
        app.product_drafts[user_id] = draft
        return draft

    if product.variants:
        if draft.variant_id not in variants:
            default = product.default_variant()
            draft.variant_id = default.id if default else None
    else:
        draft.variant_id = None
    draft.addon_ids = [addon_id for addon_id in draft.addon_ids if addon_id in addons]
    return draft


def _price(product: Product, draft: ProductDraft) -> int:
    variant = next(
        (item for item in product.variants if item.id == draft.variant_id),
        None,
    )
    addons = [addon for addon in product.addons if addon.id in draft.addon_ids]
    return unit_price(
        product.price_rub,
        variant_price_rub=variant.price_rub if variant else None,
        addon_prices=[addon.price_rub for addon in addons],
    )


async def show_product(
    app: App,
    event: MessageEvent,
    product_id: int,
) -> str | None:
    product = await app.repo.product(product_id)
    if product is None or not product.is_active:
        await app.render_event(
            event,
            "Товар не найден или снят с продажи. Посмотрите другие позиции.",
            keyboards.main_menu(await app.cart.count(event.peer_id)),
        )
        return "Товар недоступен"

    draft = _draft_for(app, event.user_id, product)
    price = _price(product, draft)
    variant_title = next(
        (variant.title for variant in product.variants if variant.id == draft.variant_id),
        None,
    )
    addon_titles = [addon.title for addon in product.addons if addon.id in draft.addon_ids]
    text = texts.product_screen(
        product,
        variant_title=variant_title,
        addon_titles=addon_titles,
        price_rub=price,
    )
    keyboard = keyboards.product_card(
        product,
        variant_id=draft.variant_id,
        addon_ids=draft.addon_ids,
        price_rub=price,
    )
    await app.render_event(event, text, keyboard)
    return None


async def select_variant(
    app: App,
    event: MessageEvent,
    product_id: int,
    variant_id: int,
) -> str | None:
    product = await app.repo.product(product_id)
    if product is None:
        return "Товар недоступен"
    draft = _draft_for(app, event.user_id, product)
    if not any(variant.id == variant_id for variant in product.variants):
        return "Такой размер недоступен"
    draft.variant_id = variant_id
    return await show_product(app, event, product_id)


async def toggle_addon(
    app: App,
    event: MessageEvent,
    product_id: int,
    addon_id: int,
    *,
    remove: bool = False,
) -> str | None:
    product = await app.repo.product(product_id)
    if product is None:
        return "Товар недоступен"
    draft = _draft_for(app, event.user_id, product)
    allowed = {addon.id for addon in product.addons}
    if addon_id not in allowed:
        return "Добавка недоступна"

    if remove:
        draft.addon_ids = [value for value in draft.addon_ids if value != addon_id]
    elif addon_id not in draft.addon_ids:
        draft.addon_ids.append(addon_id)
    return await show_product(app, event, product_id)


async def add_to_cart(
    app: App,
    event: MessageEvent,
    product_id: int,
    variant_id: int | None,
) -> str | None:
    product = await app.repo.product(product_id)
    if product is None:
        return "Товар недоступен"
    draft = _draft_for(app, event.user_id, product)

    if product.variants:
        if variant_id is not None and any(
            variant.id == variant_id for variant in product.variants
        ):
            draft.variant_id = variant_id
    else:
        draft.variant_id = None

    try:
        await app.cart.add(
            event.user_id,
            product_id,
            draft.variant_id,
            draft.addon_ids,
        )
    except CartError:
        raise
    logger.info("Пользователь %s добавил товар %s в корзину", event.user_id, product_id)
    return f"Добавлено: {product.title} · {format_money(_price(product, draft))}"
