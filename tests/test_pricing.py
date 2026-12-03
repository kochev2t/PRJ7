from datetime import date

from vk_bot.repository import PromoCode
from vk_bot.services.pricing import delivery_fee, evaluate_promo, percent_discount, unit_price


def test_unit_price_and_rounding():
    assert unit_price(290, variant_price_rub=340, addon_prices=[60, 40]) == 440
    assert percent_discount(35, 15) == 5


def test_delivery_and_promo():
    assert delivery_fee(799, "delivery", fee_rub=150, free_from_rub=800) == 150
    assert delivery_fee(800, "delivery", fee_rub=150, free_from_rub=800) == 0
    promo = PromoCode(1, "TEST", 15, 600, "2027-12-31", True)
    result = evaluate_promo(promo, 600, today=date(2026, 12, 3))
    assert result.valid and result.discount_rub == 90
