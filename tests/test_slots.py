from datetime import datetime
from zoneinfo import ZoneInfo

from vk_bot.services.slots import SlotService


def test_slots_are_future_and_end_at_2130():
    tz = ZoneInfo("Europe/Moscow")
    service = SlotService(tz=tz, open_time="08:00", close_time="22:00")
    now = datetime(2026, 12, 3, 7, 0, tzinfo=tz)
    days = service.upcoming(now)
    assert len(days) == 3
    assert days[0].slots[0].hhmm == "08:00"
    assert days[0].slots[-1].hhmm == "21:30"

