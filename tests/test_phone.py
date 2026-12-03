from vk_bot.utils import normalize_phone, validate_name


def test_phone_normalization():
    assert normalize_phone("8 (999) 123-45-67") == "+79991234567"
    assert normalize_phone("+7 999 123 45 67") == "+79991234567"
    assert normalize_phone("123") is None


def test_name_validation():
    assert validate_name("Анна-Мария")
    assert not validate_name("A")
    assert not validate_name("12345")
