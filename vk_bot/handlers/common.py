"""Вспомогательные функции handlers'ов."""

from __future__ import annotations

import re
from typing import Any

from vkbottle.bot import Message

from ..app import App

_COMMAND_RE = re.compile(r"^/[A-Za-zА-Яа-я0-9_]+(?:@[^\s]+)?")


def command_name(text: str) -> str:
    """Вернуть команду без упоминания сообщества: /start@club1 -> /start."""

    match = _COMMAND_RE.match(text.strip())
    if not match:
        return ""
    return match.group(0).split("@", maxsplit=1)[0].lower()


def is_group(message: Message) -> bool:
    return message.peer_id != message.from_id


def group_addressed(app: App, message: Message) -> bool:
    """В группе реагируем только на команду, упоминание или ответ боту."""

    text = (message.text or "").strip()
    if text.startswith("/"):
        return True
    if message.is_mentioned:
        return True
    group_id = message.group_id or app.settings.group_id
    reply = message.reply_message
    if group_id and reply and reply.from_id == -int(group_id):
        return True
    return False


def parse_int(value: str | int | None, default: int | None = None) -> int | None:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def event_payload(event: Any) -> str:
    """Достать компактное callback-действие из payload."""

    payload = getattr(event, "payload", None)
    if isinstance(payload, dict):
        raw = payload.get("c") or payload.get("cmd") or payload.get("action") or ""
        return str(raw)
    if isinstance(payload, str):
        return payload
    return ""
