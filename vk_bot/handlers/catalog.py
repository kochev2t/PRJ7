"""Категории и список товаров."""

from __future__ import annotations

from vkbottle.bot import MessageEvent

from .. import keyboards, texts
from ..app import App
from ..utils import paginate


async def show_categories(
    app: App,
    *,
    peer_id: int,
    event: MessageEvent | None = None,
    page: int = 1,
) -> None:
    categories = await app.repo.categories()
    paged = paginate(categories, page, app.settings.page_size)
    text = texts.categories_screen(paged)
    keyboard = keyboards.categories(paged)
    if event is not None:
        await app.render_event(event, text, keyboard)
    else:
        await app.send(peer_id, text, keyboard)


async def show_category(
    app: App,
    *,
    peer_id: int,
    slug: str,
    event: MessageEvent | None = None,
    page: int = 1,
) -> None:
    category = await app.repo.category_by_slug(slug)
    if category is None:
        # Совместимость со старыми/закешированными кнопками: payload мог
        # содержать id категории или её отображаемое имя вместо slug.
        try:
            category = await app.repo.category_by_id(int(slug))
        except ValueError:
            category = await app.repo.category_by_title(slug)
    if category is None:
        if event is not None:
            await app.render_event(
                event,
                "Категория не найдена. Возможно, меню обновилось.",
                keyboards.main_menu(await app.cart.count(peer_id)),
            )
        else:
            await show_categories(app, peer_id=peer_id, page=1)
        return

    products = await app.repo.product_summaries(category.id)
    paged = paginate(products, page, app.settings.page_size)
    text = texts.category_screen(category, paged)
    keyboard = keyboards.category_products(category, paged)
    if event is not None:
        await app.render_event(event, text, keyboard)
    else:
        await app.send(peer_id, text, keyboard)


async def show_price_list(
    app: App,
    *,
    peer_id: int,
    event: MessageEvent | None = None,
) -> None:
    items = await app.repo.all_product_summaries()
    text = texts.price_list_screen(items)
    keyboard = keyboards.info_back()
    if event is not None:
        await app.render_event(event, text, keyboard)
    else:
        await app.send(peer_id, text, keyboard)
