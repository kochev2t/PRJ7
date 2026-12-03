"""Генерация свободных интервалов самовывоза и доставки."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from ..utils import format_slot_hint, parse_hhmm


@dataclass(frozen=True)
class Slot:
    day: date
    at: datetime
    label: str

    @property
    def hhmm(self) -> str:
        return self.at.strftime("%H:%M")


@dataclass(frozen=True)
class SlotDay:
    day: date
    day_label: str
    slots: tuple[Slot, ...]


def day_slots(
    day: date,
    now: datetime,
    *,
    open_time: time,
    close_time: time,
    step_minutes: int = 30,
    tz: ZoneInfo,
) -> list[Slot]:
    """Слоты одного дня: от открытия до последнего начала до закрытия."""

    if step_minutes <= 0:
        raise ValueError("Шаг слотов должен быть положительным")
    open_dt = datetime.combine(day, open_time, tzinfo=tz)
    close_dt = datetime.combine(day, close_time, tzinfo=tz)
    result: list[Slot] = []
    current = open_dt
    step = timedelta(minutes=step_minutes)
    while current + step <= close_dt:
        if current > now:
            result.append(
                Slot(day=day, at=current, label=format_slot_hint(current, tz))
            )
        current += step
    return result


def upcoming_days(
    now: datetime,
    *,
    open_time: time,
    close_time: time,
    step_minutes: int = 30,
    tz: ZoneInfo,
    days: int = 3,
    lookahead_days: int = 4,
) -> list[SlotDay]:
    """Ближайшие дни с доступными слотами.

    Смотрим на `lookahead_days` вперёд: если сегодня уже поздно, покажем
    следующие дни, а не пустой экран.
    """

    result: list[SlotDay] = []
    for offset in range(max(1, lookahead_days)):
        day = now.date() + timedelta(days=offset)
        slots = day_slots(
            day,
            now,
            open_time=open_time,
            close_time=close_time,
            step_minutes=step_minutes,
            tz=tz,
        )
        if not slots:
            continue
        result.append(
            SlotDay(
                day=day,
                day_label=_day_label(day, now.date()),
                slots=tuple(slots),
            )
        )
        if len(result) >= days:
            break
    return result


def _day_label(day: date, today: date) -> str:
    if day == today:
        return f"Сегодня, {day:%d.%m}"
    if day == today + timedelta(days=1):
        return f"Завтра, {day:%d.%m}"
    return day.strftime("%d.%m")


def slot_datetime(day: date, hhmm: str, tz: ZoneInfo) -> datetime:
    """Собрать aware-datetime из даты и «HH:MM»."""

    value = parse_hhmm(hhmm)
    return datetime.combine(day, value, tzinfo=tz)


def is_valid_slot_time(value: time, *, open_time: time, close_time: time, step_minutes: int = 30) -> bool:
    """Проверить, что время попадает в сетку слотов."""

    if value < open_time:
        return False
    if value.hour * 60 + value.minute + step_minutes > close_time.hour * 60 + close_time.minute:
        return False
    return (value.hour * 60 + value.minute - (open_time.hour * 60 + open_time.minute)) % step_minutes == 0


class SlotService:
    """Слоты и время «как можно скорее» из настроек кофейни."""

    def __init__(
        self,
        *,
        tz: ZoneInfo,
        open_time: str = "08:00",
        close_time: str = "22:00",
        step_minutes: int = 30,
        days: int = 3,
        pickup_ready_minutes: int = 20,
        delivery_ready_minutes: int = 60,
    ) -> None:
        self.tz = tz
        self.open_time = parse_hhmm(open_time)
        self.close_time = parse_hhmm(close_time)
        self.step_minutes = step_minutes
        self.days = days
        self.pickup_ready_minutes = pickup_ready_minutes
        self.delivery_ready_minutes = delivery_ready_minutes

    def upcoming(self, now: datetime | None = None) -> list[SlotDay]:
        moment = now or datetime.now(tz=self.tz)
        return upcoming_days(
            moment,
            open_time=self.open_time,
            close_time=self.close_time,
            step_minutes=self.step_minutes,
            tz=self.tz,
            days=self.days,
        )

    def slot(self, day: date, hhmm: str, now: datetime | None = None) -> datetime | None:
        """Вернуть aware-datetime, если слот корректен и ещё в будущем."""

        moment = now or datetime.now(tz=self.tz)
        try:
            value = parse_hhmm(hhmm)
        except (ValueError, TypeError):
            return None
        if not is_valid_slot_time(
            value,
            open_time=self.open_time,
            close_time=self.close_time,
            step_minutes=self.step_minutes,
        ):
            return None
        result = slot_datetime(day, hhmm, self.tz)
        if result <= moment:
            return None
        if result.date() > moment.date() + timedelta(days=self.days + 1):
            return None
        return result

    def asap(self, delivery_type: str, now: datetime | None = None) -> datetime:
        moment = now or datetime.now(tz=self.tz)
        minutes = (
            self.delivery_ready_minutes
            if delivery_type == "delivery"
            else self.pickup_ready_minutes
        )
        return moment + timedelta(minutes=minutes)
