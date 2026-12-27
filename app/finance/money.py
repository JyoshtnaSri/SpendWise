import re
from decimal import Decimal, InvalidOperation

from babel.numbers import format_currency

from app.finance.currencies import COUNTRIES, CURRENCIES


AMOUNT_PATTERN = re.compile(r"^\d+(?:\.\d+)?$")
MAX_MINOR_UNITS = 999_999_999_999_999


def amount_to_minor(value: str, currency_code: str) -> int:
    currency = CURRENCIES.get(currency_code.upper())
    if currency is None:
        raise ValueError("Choose a supported currency.")
    normalized = value.strip()
    if not AMOUNT_PATTERN.fullmatch(normalized):
        raise ValueError(
            f"Enter a positive amount with no more than {currency.minor_units} decimal places."
        )
    try:
        amount = Decimal(normalized)
    except InvalidOperation as error:
        raise ValueError("Enter a valid amount.") from error
    if not amount.is_finite() or amount <= 0:
        raise ValueError("Amount must be greater than zero.")
    fractional_digits = max(0, -amount.as_tuple().exponent)
    if fractional_digits > currency.minor_units:
        raise ValueError(
            f"{currency.code} supports {currency.minor_units} decimal places."
        )
    minor_units = int(amount * (10**currency.minor_units))
    if minor_units > MAX_MINOR_UNITS:
        raise ValueError("Amount is too large.")
    return minor_units


def format_money(
    amount_minor: int,
    currency_code: str,
    country_code: str = "IN",
) -> str:
    currency = CURRENCIES.get(currency_code.upper())
    if currency is None:
        raise ValueError("Choose a supported currency.")
    country = COUNTRIES.get(country_code.upper())
    locale = country.locale if country else "en_US"
    amount = Decimal(amount_minor) / (10**currency.minor_units)
    return format_currency(amount, currency.code, locale=locale)


def minor_to_input(amount_minor: int, currency_code: str) -> str:
    currency = CURRENCIES[currency_code.upper()]
    value = Decimal(amount_minor) / (10**currency.minor_units)
    return f"{value:.{currency.minor_units}f}"


def amount_to_paise(value: str) -> int:
    """Compatibility helper for INR-only legacy callers and tests."""
    return amount_to_minor(value, "INR")


def format_inr(amount_paise: int) -> str:
    """Compatibility formatter for existing INR-only integrations."""
    return format_money(amount_paise, "INR", "IN")