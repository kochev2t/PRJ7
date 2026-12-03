"""Сборка приложения VK и запуск Long Poll."""

from __future__ import annotations

import logging
from pathlib import Path

from vkbottle import Bot
from vkbottle.bot import BotLabeler, Message, MessageEvent

from .app import App
from .config import ConfigError, load_settings, load_shop
from .db import Database, DatabaseError
from .handlers.router import handle_callback, handle_message
from .repository import Repository
from .seed import seed_database
from .services.cart import CartService
from .services.orders import OrderService
from .services.pricing import PricingService
from .services.slots import SlotService

logger = logging.getLogger(__name__)


def configure_logging(settings) -> None:  # type: ignore[no-untyped-def]
    settings.log_file.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(settings.log_file, encoding="utf-8"),
        ],
        force=True,
    )


async def build_app(settings=None) -> App:  # type: ignore[no-untyped-def]
    """Создать зависимости и подготовить локальную БД и меню."""

    if settings is None:
        settings = load_settings()
    shop = load_shop(settings.shop_path)
    db = Database(settings.db_path, settings.schema_path)
    await db.init()
    repo = Repository(db)
    if await repo.count_categories() == 0:
        counts = await seed_database(db, settings.menu_path)
        logger.info("Демо-меню импортировано: %s", counts)
    if not settings.admin_ids:
        logger.warning("VK_BOT_ADMIN_IDS пуст: админ-панель отключена")

    pricing = PricingService(
        delivery_fee_rub=settings.delivery_fee_rub,
        free_delivery_from_rub=settings.free_delivery_from_rub,
    )
    cart = CartService(repo)
    slots = SlotService(
        tz=settings.tzinfo,
        open_time=shop.open_time,
        close_time=shop.close_time,
        pickup_ready_minutes=shop.pickup_ready_minutes,
        delivery_ready_minutes=shop.delivery_ready_minutes,
    )
    orders = OrderService(
        repo,
        cart,
        pricing,
        tz=settings.tzinfo,
        pickup_ready_minutes=shop.pickup_ready_minutes,
        delivery_ready_minutes=shop.delivery_ready_minutes,
    )
    return App(
        settings=settings,
        shop=shop,
        db=db,
        repo=repo,
        cart=cart,
        pricing=pricing,
        slots=slots,
        orders=orders,
    )


def create_bot(app: App) -> Bot:
    """Создать Bot с обработчиками сообщений и callback-событий."""

    labeler = BotLabeler()

    @labeler.message()
    async def on_message(message: Message) -> None:
        await handle_message(app, message)

    @labeler.raw_event("message_event", MessageEvent)
    async def on_callback(event: MessageEvent) -> None:
        await handle_callback(app, event)

    bot = Bot(token=app.settings.bot_token, labeler=labeler)
    app.bot = bot
    return bot


async def run() -> None:
    settings = load_settings()
    configure_logging(settings)
    app = await build_app(settings)
    bot = create_bot(app)
    logger.info("Бот «Зерно» запускается через Long Poll")
    await bot.run_polling()


def main() -> None:
    import asyncio
    import sys

    try:
        asyncio.run(run())
    except (ConfigError, DatabaseError) as exc:
        print(f"Ошибка запуска: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    except KeyboardInterrupt:
        print("\nБот остановлен.")
