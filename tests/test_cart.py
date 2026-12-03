from vk_bot.services.cart import canonical_addons, parse_addon_ids


def test_cart_addons_are_canonical_and_deduplicated():
    assert parse_addon_ids('[3, 1, 3, "bad", 0]') == [1, 3]
    assert canonical_addons([3, 1, 3]) == "[1,3]"
    assert canonical_addons([]) == "[]"
