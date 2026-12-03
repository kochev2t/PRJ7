from vk_bot.services.orders import allowed_next_statuses, can_transition, customer_can_cancel


def test_order_transitions():
    assert can_transition("new", "accepted", "pickup")
    assert can_transition("ready", "completed", "pickup")
    assert can_transition("ready", "delivering", "delivery")
    assert not can_transition("completed", "ready", "pickup")
    assert customer_can_cancel("new")
    assert not customer_can_cancel("accepted")
    assert allowed_next_statuses("ready", "delivery") == ["delivering"]
