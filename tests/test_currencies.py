import pytest

from app.finance.currencies import COUNTRIES, CURRENCIES, COUNTRY_LIST, CURRENCY_LIST
from app.finance.money import amount_to_minor, format_money


@pytest.mark.parametrize(
    ("amount", "code", "expected"),
    [
        ("1234.56", "INR", 123456),
        ("12.34", "USD", 1234),
        ("19", "JPY", 19),
        ("19", "KRW", 19),
        ("1.234", "KWD", 1234),
        ("1.234", "BHD", 1234),
    ],
)
def test_amount_conversion_uses_currency_minor_unit_precision(amount, code, expected):
    assert amount_to_minor(amount, code) == expected


@pytest.mark.parametrize(
    ("amount", "code"),
    [("1.001", "INR"), ("1.1", "JPY"), ("1.2345", "KWD"), ("1", "XXX")],
)
def test_amount_conversion_rejects_precision_beyond_supported_currency(amount, code):
    with pytest.raises(ValueError):
        amount_to_minor(amount, code)


def test_legacy_inr_format_is_unchanged():
    assert format_money(123456, "INR", "IN") == "₹1,234.56"


def test_zero_and_three_decimal_currency_formatting():
    assert format_money(1250, "JPY", "JP") == "￥1,250"
    formatted_dinar = format_money(1234, "KWD", "KW")
    assert "1.234" in formatted_dinar
    assert "د.ك" in formatted_dinar


def test_requested_countries_currencies_and_eu_members_are_available():
    required = {
        "IN": "INR", "US": "USD", "GB": "GBP", "FR": "EUR", "DE": "EUR",
        "CA": "CAD", "AU": "AUD", "NZ": "NZD", "JP": "JPY", "CN": "CNY",
        "SG": "SGD", "AE": "AED", "SA": "SAR", "CH": "CHF", "KR": "KRW",
        "ZA": "ZAR", "BR": "BRL", "MX": "MXN", "ID": "IDR", "MY": "MYR",
        "TH": "THB", "PH": "PHP", "BD": "BDT", "PK": "PKR", "LK": "LKR",
        "KW": "KWD", "BH": "BHD",
    }
    assert all(COUNTRIES[code].default_currency == currency for code, currency in required.items())
    assert all(currency in CURRENCIES for currency in required.values())
    assert len(COUNTRY_LIST) >= 40
    assert len(CURRENCY_LIST) >= 25