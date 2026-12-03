"""Общие утилиты: деньги, телефоны, даты, пагинация, лимиты VK."""

from __future__ import annotations

import json
import random
import re
import secrets
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Generic, Iterable, Sequence, TypeVar
from zoneinfo import ZoneInfo

T = TypeVar("T")

UTC = timezone.utc
MAX_MESSAGE_LENGTH = 4096
MAX_BUTTON_LABEL = 40
MAX_PAYLOAD_BYTES = 255
MAX_LINE_QTY = 20
MAX_CART_QTY = 50

_PHONE_ALLOWED = re.compile(r"^[\d\s()+\-]+$")
_NAME_RE = re.compile(r"^[A-Za-zА-Яа-яЁё]+(?:[ \-][A-Za-zА-Яа-яЁё]+)*$")


def format_money(amount: int) -> str:
    """Отформатировать целые рубли: 1290 -> «1 290 ₽»."""

    return f"{int(amount):,}".replace(",", " ") + " ₽"


def normalize_phone(raw: str | None) -> str | None:
    """Привести российский номер к виду +7XXXXXXXXXX.

    Принимает 8..., +7..., 7..., а также пробелы, дефисы и скобки.
    Возвращает None, если номер не похож на российский.
    """

    if raw is None:
        return None
    text = raw.strip()
    if not text or not _PHONE_ALLOWED.fullmatch(text):
        return None
    digits = re.sub(r"\D", "", text)
    if len(digits) == 10:
        digits = "7" + digits
    elif len(digits) == 11:
        if digits[0] not in ("7", "8"):
            return None
        digits = "7" + digits[1:]
    else:
        return None
    if len(digits) != 11:
        return None
    return "+" + digits


def mask_phone(phone: str | None) -> str:
    """Замаскировать телефон для логов: +7***45-67."""

    if not phone:
        return "—"
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 6:
        return "***"
    tail = digits[-4:]
    return f"+7***{tail[:2]}-{tail[2:]}"


def validate_name(raw: str | None) -> bool:
    """Имя: 2–100 символов, буквы, пробелы и дефисы."""

    text = (raw or "").strip()
    if not 2 <= len(text) <= 100:
        return False
    return bool(_NAME_RE.fullmatch(text))


def validate_address(raw: str | None) -> bool:
    """Адрес доставки: минимум 10 символов, максимум 300."""

    text = (raw or "").strip()
    return 10 <= len(text) <= 300


def clean_comment(raw: str | None) -> str | None:
    """Обрезать комментарий; пустой комментарий превращается в None."""

    text = (raw or "").strip()
    return text or None


def validate_comment(raw: str | None) -> bool:
    return len((raw or "").strip()) <= 300


def parse_hhmm(value: str) -> time:
    """Разобрать «08:00» в time."""

    hours, minutes = value.split(":", maxsplit=1)
    return time(hour=int(hours), minute=int(minutes))


def utc_now() -> datetime:
    return datetime.now(tz=UTC)


def local_now(tz: ZoneInfo) -> datetime:
    return datetime.now(tz=tz)


def utc_now_iso() -> str:
    return utc_now().isoformat(timespec="seconds")


def to_utc_iso(value: datetime) -> str:
    """Перевести aware-datetime в UTC ISO 8601."""

    if value.tzinfo is None:
        raise ValueError("Ожидается дата с часовым поясом")
    return value.astimezone(UTC).isoformat(timespec="seconds")


def parse_iso(value: str) -> datetime:
    """Разобрать ISO 8601, поддержав суффикс Z."""

    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    result = datetime.fromisoformat(text)
    if result.tzinfo is None:
        result = result.replace(tzinfo=UTC)
    return result


def format_local_datetime(value: str | datetime, tz: ZoneInfo, *, with_time: bool = True) -> str:
    """Показать дату из БД в часовом поясе пользователя."""

    moment = parse_iso(value) if isinstance(value, str) else value
    local = moment.astimezone(tz)
    return local.strftime("%d.%m.%Y, %H:%M" if with_time else "%d.%m.%Y")


def format_slot_hint(value: datetime, tz: ZoneInfo) -> str:
    """Подпись выбранного времени для интерфейса."""

    local = value.astimezone(tz)
    today = datetime.now(tz=tz).date()
    if local.date() == today:
        prefix = "Сегодня"
    elif local.date() == today + timedelta(days=1):
        prefix = "Завтра"
    else:
        prefix = local.strftime("%d.%m")
    return f"{prefix}, {local:%H:%M}"


def local_day_bounds_utc(day: date, tz: ZoneInfo) -> tuple[str, str]:
    """Границы локального дня, переведённые в UTC ISO."""

    start = datetime.combine(day, time.min, tzinfo=tz)
    return to_utc_iso(start), to_utc_iso(start + timedelta(days=1))


def format_order_code(local_dt: datetime, number: int) -> str:
    """Код заказа Z-YYMMDD-NNNN (дата локальная)."""

    return f"Z-{local_dt:%y%m%d}-{number % 10000:04d}"


def new_random_id() -> int:
    """random_id для messages.send."""

    return secrets.randbelow(2_147_483_647) + 1


def random_order_seq() -> int:
    return random.randint(0, 9999)


@dataclass(frozen=True)
class Page(Generic[T]):
    """Результат пагинации (страницы нумеруются с 1)."""

    items: list[T]
    page: int
    pages: int
    total: int


def paginate(items: Sequence[T] | Iterable[T], page: int, page_size: int) -> Page[T]:
    """Нарезать последовательность на страницы, мягко исправив номер."""

    values = list(items)
    if page_size <= 0:
        raise ValueError("page_size должен быть положительным")
    total = len(values)
    pages = max(1, (total + page_size - 1) // page_size)
    current = min(max(1, int(page)), pages)
    start = (current - 1) * page_size
    return Page(items=values[start : start + page_size], page=current, pages=pages, total=total)


def clip(text: str, limit: int = MAX_MESSAGE_LENGTH) -> str:
    """Гарантировать лимит сообщения VK."""

    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def button_label(text: str, limit: int = MAX_BUTTON_LABEL) -> str:
    """Обрезать подпись кнопки до безопасной длины."""

    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def check_payload(payload: str | dict[str, object]) -> None:
    """Проверить, что payload укладывается в 255 байт."""

    raw = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    if len(raw.encode("utf-8")) > MAX_PAYLOAD_BYTES:
        raise ValueError("payload длиннее 255 байт")


def plural_ru(number: int, one: str, few: str, many: str) -> str:
    """Русское склонение: 1 позиция, 2 позиции, 5 позиций."""

    number = abs(number) % 100
    if 11 <= number <= 19:
        return many
    last = number % 10
    if last == 1:
        return one
    if 2 <= last <= 4:
        return few
    return many


def mask_text(value: str | None, visible: int = 6) -> str:
    """Сократить потенциально персональную строку для логов."""

    if not value:
        return "—"
    text = value.strip()
    if len(text) <= visible:
        return text[0] + "***" if text else "—"
    return text[:visible] + "…"
