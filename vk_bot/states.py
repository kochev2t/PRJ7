"""Состояния оформления заказа (FSM vkbottle)."""

from __future__ import annotations

from vkbottle import BaseStateGroup


class CheckoutState(BaseStateGroup):
    DELIVERY_TYPE = "checkout_delivery_type"
    TIME = "checkout_time"
    NAME = "checkout_name"
    PHONE = "checkout_phone"
    ADDRESS = "checkout_address"
    COMMENT = "checkout_comment"
    PROMO = "checkout_promo"
    PAYMENT = "checkout_payment"
    CONFIRM = "checkout_confirm"


CHECKOUT_STATES = {
    CheckoutState.DELIVERY_TYPE,
    CheckoutState.TIME,
    CheckoutState.NAME,
    CheckoutState.PHONE,
    CheckoutState.ADDRESS,
    CheckoutState.COMMENT,
    CheckoutState.PROMO,
    CheckoutState.PAYMENT,
    CheckoutState.CONFIRM,
}
