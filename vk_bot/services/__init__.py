"""Сервисы бизнес-логики."""

from __future__ import annotations


class ServiceError(Exception):
    """Ошибка, которую можно показать пользователю."""

    def __init__(self, message: str, *, code: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class CartError(ServiceError):
    """Ошибка корзины."""


class CheckoutError(ServiceError):
    """Ошибка оформления заказа."""


class SlotExpiredError(CheckoutError):
    """Выбранное время уже прошло."""


class OrderError(ServiceError):
    """Ошибка работы с заказом."""


class TransitionError(OrderError):
    """Недопустимый переход статуса."""
