"""FSM оформления заказа: способ получения, время, контакты, оплата."""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any

from vkbottle.bot import Message, MessageEvent

from .. import keyboards, texts
from ..app import App
from ..services import CartError, CheckoutError, ServiceError, SlotExpiredError
from ..services.pricing import PromoResult, Totals
from ..states import CheckoutState
from ..utils import (
    format_local_datetime,
    format_money,
    normalize_phone,
    parse_iso,
    to_utc_iso,
    utc_now,
    validate_address,
    validate_comment,
    validate_name,
)
from .cart import show_cart

logger = logging.getLogger(__name__)

SKIP_WORDS = {"пропустить", "нет", "-", "—", "без", "не нужно", "пропуск"}


def _skip(text: str) -> bool:
    return text.strip().lower() in SKIP_WORDS


def _is(state: Any, target: CheckoutState) -> bool:
    return state == target


async def _load(app: App, peer_id: int) -> tuple[Any, dict[str, Any]] | None:
    peer = await app.state(peer_id)
    if peer is None:
        return None
    return peer.state, dict(peer.payload)


async def _set_edit(
    app: App,
    event: MessageEvent,
    state: CheckoutState,
    draft: dict[str, Any],
    text: str,
    keyboard: str,
) -> None:
    await app.set_state(event.peer_id, state, draft)
    await app.render_event(event, text, keyboard)


async def _set_send(
    app: App,
    peer_id: int,
    state: CheckoutState,
    draft: dict[str, Any],
    text: str,
    keyboard: str,
    *,
    prefix: str | None = None,
) -> None:
    await app.set_state(peer_id, state, draft)
    full = f"{prefix}\n\n{text}" if prefix else text
    await app.send(peer_id, full, keyboard)


async def start_checkout(app: App, event: MessageEvent) -> str | None:
    try:
        await app.cart.require_available(event.user_id)
    except CartError as exc:
        await show_cart(app, peer_id=event.peer_id, event=event)
        return exc.message

    draft: dict[str, Any] = {}
    await _show_type(app, event, draft)
    return None


async def _show_type(app: App, event: MessageEvent, draft: dict[str, Any]) -> None:
    view = await app.cart.lines(event.user_id)
    if not view.lines:
        await app.clear_state(event.peer_id)
        await show_cart(app, peer_id=event.peer_id, event=event)
        return
    text = texts.checkout_type_screen(
        app.shop,
        view,
        delivery_fee=app.settings.delivery_fee_rub,
        free_from=app.settings.free_delivery_from_rub,
    )
    await _set_edit(app, event, CheckoutState.DELIVERY_TYPE, draft, text, keyboards.checkout_type())


async def _show_time(
    app: App,
    event: MessageEvent,
    draft: dict[str, Any],
    *,
    prefix: str | None = None,
) -> None:
    delivery_type = str(draft.get("delivery_type") or "pickup")
    days = app.slots.upcoming()
    text = texts.checkout_time_screen(delivery_type, app.shop)
    if not days:
        text += "\n\nНа ближайшие дни свободных интервалов нет — можно выбрать «как можно скорее»."
    if prefix:
        text = f"{prefix}\n\n{text}"
    await _set_edit(app, event, CheckoutState.TIME, draft, text, keyboards.checkout_days(days, delivery_type))


async def _show_slots(
    app: App,
    event: MessageEvent,
    draft: dict[str, Any],
    day: date,
) -> None:
    days = app.slots.upcoming()
    chosen = next((item for item in days if item.day == day), None)
    if chosen is None or not chosen.slots:
        await _show_time(app, event, draft, prefix="На этот день свободных интервалов нет.")
        return
    draft = dict(draft)
    draft["slot_date"] = day.isoformat()
    text = texts.checkout_slots_screen(chosen.day_label)
    await _set_edit(
        app,
        event,
        CheckoutState.TIME,
        draft,
        text,
        keyboards.checkout_slots(chosen, chosen.slots, str(draft.get("delivery_type") or "pickup")),
    )


async def _user_hints(app: App, user_id: int) -> tuple[str | None, str | None]:
    user = await app.repo.user(user_id)
    if user is None:
        return None, None
    return user.first_name, user.phone


async def _show_name(app: App, event: MessageEvent, draft: dict[str, Any]) -> None:
    first_name, _ = await _user_hints(app, event.user_id)
    await _set_edit(
        app,
        event,
        CheckoutState.NAME,
        draft,
        texts.ask_name(draft.get("name") or first_name),
        keyboards.checkout_name(),
    )


async def _show_phone(app: App, event: MessageEvent, draft: dict[str, Any]) -> None:
    _, saved_phone = await _user_hints(app, event.user_id)
    await _set_edit(
        app,
        event,
        CheckoutState.PHONE,
        draft,
        texts.ask_phone(saved_phone),
        keyboards.checkout_phone(),
    )


async def _show_address(app: App, event: MessageEvent, draft: dict[str, Any]) -> None:
    await _set_edit(
        app,
        event,
        CheckoutState.ADDRESS,
        draft,
        texts.ask_address(),
        keyboards.checkout_address(),
    )


async def _show_comment(app: App, event: MessageEvent, draft: dict[str, Any]) -> None:
    await _set_edit(
        app,
        event,
        CheckoutState.COMMENT,
        draft,
        texts.ask_comment(),
        keyboards.checkout_comment(),
    )


async def _show_promo(app: App, event: MessageEvent, draft: dict[str, Any]) -> None:
    await _set_edit(
        app,
        event,
        CheckoutState.PROMO,
        draft,
        texts.ask_promo(),
        keyboards.checkout_promo(),
    )


async def _totals(
    app: App, user_id: int, draft: dict[str, Any]
) -> tuple[Any, PromoResult | None, Totals]:
    view = await app.cart.require_available(user_id)
    subtotal = view.subtotal_rub
    promo_result: PromoResult | None = None
    code = str(draft.get("promo_code") or "").strip().upper()
    if code:
        promo = await app.repo.promo(code)
        promo_result = app.pricing.evaluate_promo(
            promo, subtotal, today=utc_now().astimezone(app.settings.tzinfo).date()
        )
    discount = promo_result.discount_rub if promo_result and promo_result.valid else 0
    totals = app.pricing.totals(
        subtotal,
        discount_rub=discount,
        delivery_type=str(draft.get("delivery_type") or "pickup"),
    )
    return view, promo_result, totals


def _promo_note(code: str | None, result: PromoResult | None) -> str | None:
    if not code:
        return None
    if result is None:
        return None
    if result.valid:
        return f"Промокод {code}: −{format_money(result.discount_rub)}"
    return f"Промокод {code} не применён: {result.message}"


def _desired_label(app: App, draft: dict[str, Any]) -> str:
    if draft.get("asap"):
        minutes = (
            app.shop.delivery_ready_minutes
            if draft.get("delivery_type") == "delivery"
            else app.shop.pickup_ready_minutes
        )
        return f"Как можно скорее (примерно {minutes} мин)"
    raw = draft.get("desired_at")
    if raw:
        try:
            return format_local_datetime(str(raw), app.settings.tzinfo)
        except ValueError:
            pass
    return "не выбрано"


async def _show_payment(
    app: App,
    event: MessageEvent,
    draft: dict[str, Any],
    *,
    prefix: str | None = None,
) -> str | None:
    try:
        view, promo_result, totals = await _totals(app, event.user_id, draft)
    except CartError as exc:
        await app.clear_state(event.peer_id)
        await show_cart(app, peer_id=event.peer_id, event=event)
        return exc.message
    note = _promo_note(str(draft.get("promo_code") or ""), promo_result)
    text = texts.ask_payment(
        totals.subtotal_rub, totals.discount_rub, totals.delivery_fee_rub, totals.total_rub
    )
    if note and not prefix:
        text = f"{note}\n\n{text}"
    await _set_edit(
        app,
        event,
        CheckoutState.PAYMENT,
        draft,
        f"{prefix}\n\n{text}" if prefix else text,
        keyboards.checkout_payment(),
    )
    return None


async def _show_confirm(
    app: App,
    event: MessageEvent,
    draft: dict[str, Any],
    *,
    price_note: str | None = None,
) -> str | None:
    try:
        view, promo_result, totals = await _totals(app, event.user_id, draft)
    except CartError as exc:
        await app.clear_state(event.peer_id)
        await show_cart(app, peer_id=event.peer_id, event=event)
        return exc.message

    text = texts.checkout_confirm_screen(
        shop=app.shop,
        tz=app.settings.tzinfo,
        draft=draft,
        cart=view,
        subtotal_rub=totals.subtotal_rub,
        discount_rub=totals.discount_rub,
        delivery_fee_rub=totals.delivery_fee_rub,
        total_rub=totals.total_rub,
        desired_label=_desired_label(app, draft),
        promo_note=_promo_note(str(draft.get("promo_code") or ""), promo_result),
        price_note=price_note,
    )
    await _set_edit(app, event, CheckoutState.CONFIRM, draft, text, keyboards.checkout_confirm())
    return None


async def handle_text(app: App, message: Message, state_peer: Any) -> None:
    state = state_peer.state
    draft = dict(state_peer.payload)
    text = (message.text or "").strip()

    if _is(state, CheckoutState.NAME):
        if not validate_name(text):
            await app.send(
                message.peer_id,
                "Имя должно быть от 2 до 100 символов и содержать буквы. Попробуйте ещё раз.",
                keyboards.checkout_name(),
            )
            return
        draft["name"] = text
        await _send_phone(app, message.peer_id, draft)
        return

    if _is(state, CheckoutState.PHONE):
        phone = normalize_phone(text)
        if phone is None:
            await app.send(
                message.peer_id,
                "Не удалось распознать номер. Пришлите телефон в формате +7 999 123-45-67.",
                keyboards.checkout_phone(),
            )
            return
        draft["phone"] = phone
        if draft.get("delivery_type") == "delivery":
            await _send_address(app, message.peer_id, draft)
        else:
            await _send_comment(app, message.peer_id, draft)
        return

    if _is(state, CheckoutState.ADDRESS):
        if not validate_address(text):
            await app.send(
                message.peer_id,
                "Адрес должен быть не короче 10 символов. Например: ул. Профсоюзная, 12, кв. 5.",
                keyboards.checkout_address(),
            )
            return
        draft["address"] = text
        await _send_comment(app, message.peer_id, draft)
        return

    if _is(state, CheckoutState.COMMENT):
        if _skip(text):
            draft["comment"] = None
        elif not validate_comment(text):
            await app.send(
                message.peer_id,
                "Комментарий длиннее 300 символов. Сократите его или нажмите «Пропустить».",
                keyboards.checkout_comment(),
            )
            return
        else:
            draft["comment"] = text
        await _send_promo(app, message.peer_id, draft)
        return

    if _is(state, CheckoutState.PROMO):
        if _skip(text):
            draft["promo_code"] = None
            await _send_payment_after_promo(app, message.peer_id, draft, None, None)
            return
        code = text.upper()[:32]
        try:
            view = await app.cart.require_available(message.from_id)
        except CartError as exc:
            await app.clear_state(message.peer_id)
            await show_cart(app, peer_id=message.peer_id)
            await app.send(message.peer_id, exc.message)
            return
        promo = await app.repo.promo(code)
        result = app.pricing.evaluate_promo(
            promo, view.subtotal_rub, today=utc_now().astimezone(app.settings.tzinfo).date()
        )
        if result.valid:
            draft["promo_code"] = code
        else:
            draft["promo_code"] = None
        await _send_payment_after_promo(app, message.peer_id, draft, code, result)
        return

    await app.send(
        message.peer_id,
        "Сейчас нужно выбрать вариант кнопками под сообщением. "
        "Чтобы выйти из оформления, отправьте /cancel.",
    )


async def _send_phone(app: App, peer_id: int, draft: dict[str, Any]) -> None:
    _, saved_phone = await _user_hints(app, peer_id)
    await _set_send(
        app,
        peer_id,
        CheckoutState.PHONE,
        draft,
        texts.ask_phone(saved_phone),
        keyboards.checkout_phone(),
    )


async def _send_address(app: App, peer_id: int, draft: dict[str, Any]) -> None:
    await _set_send(
        app, peer_id, CheckoutState.ADDRESS, draft, texts.ask_address(), keyboards.checkout_address()
    )


async def _send_comment(app: App, peer_id: int, draft: dict[str, Any]) -> None:
    await _set_send(
        app, peer_id, CheckoutState.COMMENT, draft, texts.ask_comment(), keyboards.checkout_comment()
    )


async def _send_promo(app: App, peer_id: int, draft: dict[str, Any]) -> None:
    await _set_send(
        app, peer_id, CheckoutState.PROMO, draft, texts.ask_promo(), keyboards.checkout_promo()
    )


async def _send_payment_after_promo(
    app: App,
    peer_id: int,
    draft: dict[str, Any],
    code: str | None,
    result: PromoResult | None,
) -> None:
    try:
        view, promo_result, totals = await _totals(app, peer_id, draft)
    except CartError as exc:
        await app.clear_state(peer_id)
        await show_cart(app, peer_id=peer_id)
        await app.send(peer_id, exc.message)
        return
    note = texts.promo_result_message(result.valid, result.message) if result else None
    if result and not result.valid:
        note = f"Промокод не применён.\n{note}"
    if result and result.valid:
        note = f"✅ {result.message}"
    text = texts.ask_payment(
        totals.subtotal_rub, totals.discount_rub, totals.delivery_fee_rub, totals.total_rub
    )
    await _set_send(
        app,
        peer_id,
        CheckoutState.PAYMENT,
        draft,
        f"{note}\n\n{text}" if note else text,
        keyboards.checkout_payment(),
    )


async def _advance_after_type(app: App, event: MessageEvent, draft: dict[str, Any]) -> None:
    draft = dict(draft)
    draft.pop("asap", None)
    draft.pop("desired_at", None)
    draft.pop("slot_date", None)
    draft.pop("payment_method", None)
    await _show_time(app, event, draft)


async def handle_callback(app: App, event: MessageEvent, action: str) -> str | None:
    if action == "chk":
        return await start_checkout(app, event)

    if action == "chk:cancel":
        await app.clear_state(event.peer_id)
        await show_cart(app, peer_id=event.peer_id, event=event)
        return "Оформление отменено"

    loaded = await _load(app, event.peer_id)
    if action.startswith("chk:") and loaded is None and action not in ("chk", "chk:cancel"):
        return "Кнопка устарела. Начните оформление заново из корзины."
    if loaded is None:
        return "Кнопка устарела"
    state, draft = loaded

    if action in ("chk:type:pickup", "chk:type:delivery"):
        draft["delivery_type"] = action.rsplit(":", maxsplit=1)[-1]
        draft["address"] = draft.get("address") if draft["delivery_type"] == "delivery" else None
        await _advance_after_type(app, event, draft)
        return None

    if action == "chk:type":
        await _show_type(app, event, draft)
        return None

    if action == "chk:time":
        draft.pop("slot_date", None)
        await _show_time(app, event, draft)
        return None

    if action.startswith("chk:date:"):
        raw = action.split(":", maxsplit=2)[2]
        try:
            day = date.fromisoformat(raw)
        except ValueError:
            return "Некорректная дата"
        await _show_slots(app, event, draft, day)
        return None

    if action.startswith("chk:slot:"):
        hhmm = action.split(":", maxsplit=2)[2]
        raw_day = draft.get("slot_date")
        if not raw_day:
            await _show_time(app, event, draft)
            return "Сначала выберите день"
        try:
            day = date.fromisoformat(str(raw_day))
        except ValueError:
            await _show_time(app, event, draft)
            return "Выберите день заново"
        slot = app.slots.slot(day, hhmm)
        if slot is None:
            await _show_slots(app, event, draft, day)
            return "Это время уже прошло. Выберите другой интервал"
        draft["asap"] = False
        draft["desired_at"] = to_utc_iso(slot)
        await _show_name(app, event, draft)
        return None

    if action == "chk:asap":
        draft["asap"] = True
        draft.pop("desired_at", None)
        draft.pop("slot_date", None)
        await _show_name(app, event, draft)
        return None

    if action == "chk:back":
        if _is(state, CheckoutState.NAME):
            await _show_time(app, event, draft)
        elif _is(state, CheckoutState.PHONE):
            await _show_name(app, event, draft)
        elif _is(state, CheckoutState.ADDRESS):
            await _show_phone(app, event, draft)
        elif _is(state, CheckoutState.COMMENT):
            if draft.get("delivery_type") == "delivery":
                await _show_address(app, event, draft)
            else:
                await _show_phone(app, event, draft)
        elif _is(state, CheckoutState.PROMO):
            await _show_comment(app, event, draft)
        elif _is(state, CheckoutState.PAYMENT):
            await _show_promo(app, event, draft)
        else:
            await _show_type(app, event, draft)
        return None

    if action == "chk:skip":
        if _is(state, CheckoutState.COMMENT):
            draft["comment"] = None
            await _show_promo(app, event, draft)
        elif _is(state, CheckoutState.PROMO):
            draft["promo_code"] = None
            await _show_payment(app, event, draft)
        else:
            return "Кнопка устарела"
        return None

    if action.startswith("chk:pay:"):
        method = action.rsplit(":", maxsplit=1)[-1]
        if method not in ("card", "cash"):
            return "Выберите карту или наличные"
        draft["payment_method"] = method
        return await _show_confirm(app, event, draft)

    if action == "chk:edit":
        await _show_type(app, event, draft)
        return None

    if action == "chk:confirm":
        return await _confirm(app, event, state, draft)

    return "Кнопка устарела"


async def _confirm(
    app: App,
    event: MessageEvent,
    state: Any,
    draft: dict[str, Any],
) -> str | None:
    """Защитить подтверждение от двойного нажатия."""

    async with app.lock_for(event.user_id):
        current = await app.state(event.peer_id)
        if current is None or not _is(current.state, CheckoutState.CONFIRM):
            return "Заказ уже оформляется или кнопка устарела"
        return await _confirm_once(app, event, current.state, dict(current.payload))


async def _confirm_once(
    app: App,
    event: MessageEvent,
    state: Any,
    draft: dict[str, Any],
) -> str | None:
    if not _is(state, CheckoutState.CONFIRM):
        return "Кнопка устарела"

    try:
        view = await app.cart.require_available(event.user_id)
    except CartError as exc:
        await app.clear_state(event.peer_id)
        await show_cart(app, peer_id=event.peer_id, event=event)
        return exc.message

    if view.price_changes:
        old = view.snapshot_subtotal_rub
        await app.cart.sync_prices(view)
        new_view = await app.cart.lines(event.user_id)
        note = (
            f"Цены обновились: товары были {format_money(old)}, "
            f"стали {format_money(new_view.subtotal_rub)}. "
            "Проверьте сумму и подтвердите ещё раз."
        )
        await _show_confirm(app, event, draft, price_note=note)
        return "Цены обновились, подтвердите ещё раз"

    if not draft.get("asap") and draft.get("desired_at"):
        try:
            desired = parse_iso(str(draft["desired_at"]))
        except ValueError:
            desired = None
        if desired is not None and desired <= utc_now():
            draft.pop("desired_at", None)
            draft.pop("slot_date", None)
            await _show_time(app, event, draft)
            return "Это время уже прошло. Выберите другой интервал"

    try:
        order = await app.orders.create_from_draft(event.user_id, draft)
    except SlotExpiredError:
        draft.pop("desired_at", None)
        draft.pop("slot_date", None)
        await _show_time(app, event, draft)
        return "Это время уже прошло. Выберите другой интервал"
    except CheckoutError as exc:
        await app.clear_state(event.peer_id)
        await show_cart(app, peer_id=event.peer_id, event=event)
        return exc.message
    except Exception:
        logger.exception("Не удалось создать заказ для пользователя %s", event.user_id)
        return "Не удалось создать заказ. Корзина сохранена — попробуйте ещё раз."

    await app.clear_state(event.peer_id)
    text = texts.order_success(order, app.shop, app.settings.tzinfo)
    await app.render_event(event, text, keyboards.success(order.id, 0))
    try:
        await app.notify_admins_new_order(order)
    except Exception:
        logger.exception("Ошибка уведомления админов о заказе %s", order.code)
    return None
