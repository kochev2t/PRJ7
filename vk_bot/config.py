"""Конфигурация приложения и загрузка данных кофейни."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Annotated, Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, BeforeValidator, Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class ConfigError(RuntimeError):
    """Понятная пользователю ошибка конфигурации."""


def _parse_admin_ids(value: Any) -> list[int]:
    if value is None or value == "":
        return []
    if isinstance(value, (list, tuple, set)):
        parts = value
    else:
        parts = re.split(r"[\s,;]+", str(value))
    result: list[int] = []
    for part in parts:
        text = str(part).strip()
        if not text:
            continue
        try:
            number = int(text)
        except ValueError as exc:
            raise ValueError("ID администраторов должны быть числами") from exc
        if number > 0 and number not in result:
            result.append(number)
    return result


AdminIds = Annotated[list[int], NoDecode, BeforeValidator(_parse_admin_ids)]


class Settings(BaseSettings):
    """Настройки из `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="VK_BOT_",
        case_sensitive=False,
        extra="ignore",
    )

    token: SecretStr = SecretStr("")
    group_id: int = 0
    admin_ids: AdminIds = Field(default_factory=list)

    db_path: Path = Path("data/zerno.db")
    shop_path: Path = Path("data/shop.json")
    menu_path: Path = Path("data/menu.json")
    schema_path: Path = Path("db/schema.sql")

    log_level: str = "INFO"
    log_file: Path = Path("logs/bot.log")

    timezone: str = "Europe/Moscow"
    delivery_fee_rub: int = 150
    free_delivery_from_rub: int = 800
    page_size: int = 6

    @field_validator("group_id")
    @classmethod
    def _validate_group_id(cls, value: int) -> int:
        if value < 0:
            raise ValueError("VK_BOT_GROUP_ID не может быть отрицательным")
        return value

    @field_validator("delivery_fee_rub", "free_delivery_from_rub")
    @classmethod
    def _validate_non_negative(cls, value: int) -> int:
        if value < 0:
            raise ValueError("Суммы не могут быть отрицательными")
        return value

    @field_validator("page_size")
    @classmethod
    def _validate_page_size(cls, value: int) -> int:
        if not 4 <= value <= 10:
            raise ValueError("VK_BOT_PAGE_SIZE должен быть в пределах 4–10")
        return value

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"Неизвестный часовой пояс: {value}") from exc
        return value

    @property
    def tzinfo(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @property
    def bot_token(self) -> str:
        return self.token.get_secret_value().strip()

    @property
    def is_admin_panel_enabled(self) -> bool:
        return bool(self.admin_ids)


class ShopInfo(BaseModel):
    """Описание кофейни из `data/shop.json`."""

    name: str
    full_name: str
    city: str
    address: str
    phone: str
    hours: str
    open_time: str
    close_time: str
    vk_url: str
    site_url: str
    map_url: str
    pickup_ready_minutes: int
    delivery_ready_minutes: int
    delivery_zone: str
    payment: str
    greeting: str
    about: str
    delivery_note: str
    contacts_note: str

    @field_validator("pickup_ready_minutes", "delivery_ready_minutes")
    @classmethod
    def _validate_minutes(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("Время приготовления должно быть положительным")
        return value


def load_settings(*, require_token: bool = True) -> Settings:
    """Загрузить и провалидировать настройки.

    `require_token=False` используется командой seed, которой токен не нужен.
    """

    try:
        settings = Settings()
    except ValidationError as exc:
        messages: list[str] = []
        for error in exc.errors():
            location = ".".join(str(part) for part in error.get("loc", ()))
            messages.append(f"{location}: {error.get('msg', 'неверное значение')}")
        raise ConfigError("; ".join(messages) or "неверные настройки") from exc

    if require_token and not settings.bot_token:
        raise ConfigError(
            "VK_BOT_TOKEN не заполнен. Скопируйте .env.example в .env и укажите токен сообщества."
        )
    return settings


def load_shop(path: Path) -> ShopInfo:
    """Прочитать данные кофейни из JSON."""

    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"Не удалось прочитать {path}: {exc}") from exc

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Некорректный JSON в {path}: строка {exc.lineno}") from exc

    try:
        return ShopInfo.model_validate(data)
    except ValidationError as exc:
        raise ConfigError(f"В {path} не хватает или неверны поля: {exc}") from exc
