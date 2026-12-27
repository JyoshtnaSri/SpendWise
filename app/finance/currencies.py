from dataclasses import dataclass


@dataclass(frozen=True)
class CurrencyInfo:
    code: str
    name: str
    symbol: str
    minor_units: int
    countries: tuple[str, ...]


@dataclass(frozen=True)
class CountryInfo:
    code: str
    name: str
    flag: str
    default_currency: str
    timezone: str
    locale: str


CURRENCY_LIST = (
    CurrencyInfo("INR", "Indian Rupee", "₹", 2, ("India",)),
    CurrencyInfo("USD", "US Dollar", "$", 2, ("United States",)),
    CurrencyInfo("GBP", "British Pound", "£", 2, ("United Kingdom",)),
    CurrencyInfo("EUR", "Euro", "€", 2, ("Euro area",)),
    CurrencyInfo("CAD", "Canadian Dollar", "$", 2, ("Canada",)),
    CurrencyInfo("AUD", "Australian Dollar", "$", 2, ("Australia",)),
    CurrencyInfo("NZD", "New Zealand Dollar", "$", 2, ("New Zealand",)),
    CurrencyInfo("JPY", "Japanese Yen", "¥", 0, ("Japan",)),
    CurrencyInfo("CNY", "Chinese Yuan", "¥", 2, ("China",)),
    CurrencyInfo("SGD", "Singapore Dollar", "$", 2, ("Singapore",)),
    CurrencyInfo("AED", "UAE Dirham", "د.إ", 2, ("United Arab Emirates",)),
    CurrencyInfo("SAR", "Saudi Riyal", "ر.س", 2, ("Saudi Arabia",)),
    CurrencyInfo("CHF", "Swiss Franc", "CHF", 2, ("Switzerland",)),
    CurrencyInfo("KRW", "South Korean Won", "₩", 0, ("South Korea",)),
    CurrencyInfo("ZAR", "South African Rand", "R", 2, ("South Africa",)),
    CurrencyInfo("BRL", "Brazilian Real", "R$", 2, ("Brazil",)),
    CurrencyInfo("MXN", "Mexican Peso", "$", 2, ("Mexico",)),
    CurrencyInfo("IDR", "Indonesian Rupiah", "Rp", 2, ("Indonesia",)),
    CurrencyInfo("MYR", "Malaysian Ringgit", "RM", 2, ("Malaysia",)),
    CurrencyInfo("THB", "Thai Baht", "฿", 2, ("Thailand",)),
    CurrencyInfo("PHP", "Philippine Peso", "₱", 2, ("Philippines",)),
    CurrencyInfo("BDT", "Bangladeshi Taka", "৳", 2, ("Bangladesh",)),
    CurrencyInfo("PKR", "Pakistani Rupee", "₨", 2, ("Pakistan",)),
    CurrencyInfo("LKR", "Sri Lankan Rupee", "රු", 2, ("Sri Lanka",)),
    CurrencyInfo("KWD", "Kuwaiti Dinar", "د.ك", 3, ("Kuwait",)),
    CurrencyInfo("BHD", "Bahraini Dinar", "د.ب", 3, ("Bahrain",)),
)

CURRENCIES = {currency.code: currency for currency in CURRENCY_LIST}


COUNTRY_LIST = (
    CountryInfo("IN", "India", "🇮🇳", "INR", "Asia/Kolkata", "en_IN"),
    CountryInfo("US", "United States", "🇺🇸", "USD", "America/New_York", "en_US"),
    CountryInfo("GB", "United Kingdom", "🇬🇧", "GBP", "Europe/London", "en_GB"),
    CountryInfo("AT", "Austria", "🇦🇹", "EUR", "Europe/Vienna", "de_AT"),
    CountryInfo("BE", "Belgium", "🇧🇪", "EUR", "Europe/Brussels", "fr_BE"),
    CountryInfo("HR", "Croatia", "🇭🇷", "EUR", "Europe/Zagreb", "hr_HR"),
    CountryInfo("CY", "Cyprus", "🇨🇾", "EUR", "Asia/Nicosia", "el_CY"),
    CountryInfo("EE", "Estonia", "🇪🇪", "EUR", "Europe/Tallinn", "et_EE"),
    CountryInfo("FI", "Finland", "🇫🇮", "EUR", "Europe/Helsinki", "fi_FI"),
    CountryInfo("FR", "France", "🇫🇷", "EUR", "Europe/Paris", "fr_FR"),
    CountryInfo("DE", "Germany", "🇩🇪", "EUR", "Europe/Berlin", "de_DE"),
    CountryInfo("GR", "Greece", "🇬🇷", "EUR", "Europe/Athens", "el_GR"),
    CountryInfo("IE", "Ireland", "🇮🇪", "EUR", "Europe/Dublin", "en_IE"),
    CountryInfo("IT", "Italy", "🇮🇹", "EUR", "Europe/Rome", "it_IT"),
    CountryInfo("LV", "Latvia", "🇱🇻", "EUR", "Europe/Riga", "lv_LV"),
    CountryInfo("LT", "Lithuania", "🇱🇹", "EUR", "Europe/Vilnius", "lt_LT"),
    CountryInfo("LU", "Luxembourg", "🇱🇺", "EUR", "Europe/Luxembourg", "fr_LU"),
    CountryInfo("MT", "Malta", "🇲🇹", "EUR", "Europe/Malta", "en_MT"),
    CountryInfo("NL", "Netherlands", "🇳🇱", "EUR", "Europe/Amsterdam", "nl_NL"),
    CountryInfo("PT", "Portugal", "🇵🇹", "EUR", "Europe/Lisbon", "pt_PT"),
    CountryInfo("SK", "Slovakia", "🇸🇰", "EUR", "Europe/Bratislava", "sk_SK"),
    CountryInfo("SI", "Slovenia", "🇸🇮", "EUR", "Europe/Ljubljana", "sl_SI"),
    CountryInfo("ES", "Spain", "🇪🇸", "EUR", "Europe/Madrid", "es_ES"),
    CountryInfo("CA", "Canada", "🇨🇦", "CAD", "America/Toronto", "en_CA"),
    CountryInfo("AU", "Australia", "🇦🇺", "AUD", "Australia/Sydney", "en_AU"),
    CountryInfo("NZ", "New Zealand", "🇳🇿", "NZD", "Pacific/Auckland", "en_NZ"),
    CountryInfo("JP", "Japan", "🇯🇵", "JPY", "Asia/Tokyo", "ja_JP"),
    CountryInfo("CN", "China", "🇨🇳", "CNY", "Asia/Shanghai", "zh_Hans_CN"),
    CountryInfo("SG", "Singapore", "🇸🇬", "SGD", "Asia/Singapore", "en_SG"),
    CountryInfo("AE", "United Arab Emirates", "🇦🇪", "AED", "Asia/Dubai", "en_AE"),
    CountryInfo("SA", "Saudi Arabia", "🇸🇦", "SAR", "Asia/Riyadh", "ar_SA"),
    CountryInfo("CH", "Switzerland", "🇨🇭", "CHF", "Europe/Zurich", "de_CH"),
    CountryInfo("KR", "South Korea", "🇰🇷", "KRW", "Asia/Seoul", "ko_KR"),
    CountryInfo("ZA", "South Africa", "🇿🇦", "ZAR", "Africa/Johannesburg", "en_ZA"),
    CountryInfo("BR", "Brazil", "🇧🇷", "BRL", "America/Sao_Paulo", "pt_BR"),
    CountryInfo("MX", "Mexico", "🇲🇽", "MXN", "America/Mexico_City", "es_MX"),
    CountryInfo("ID", "Indonesia", "🇮🇩", "IDR", "Asia/Jakarta", "id_ID"),
    CountryInfo("MY", "Malaysia", "🇲🇾", "MYR", "Asia/Kuala_Lumpur", "ms_MY"),
    CountryInfo("TH", "Thailand", "🇹🇭", "THB", "Asia/Bangkok", "th_TH"),
    CountryInfo("PH", "Philippines", "🇵🇭", "PHP", "Asia/Manila", "en_PH"),
    CountryInfo("BD", "Bangladesh", "🇧🇩", "BDT", "Asia/Dhaka", "bn_BD"),
    CountryInfo("PK", "Pakistan", "🇵🇰", "PKR", "Asia/Karachi", "en_PK"),
    CountryInfo("LK", "Sri Lanka", "🇱🇰", "LKR", "Asia/Colombo", "si_LK"),
    CountryInfo("KW", "Kuwait", "🇰🇼", "KWD", "Asia/Kuwait", "ar_KW"),
    CountryInfo("BH", "Bahrain", "🇧🇭", "BHD", "Asia/Bahrain", "ar_BH"),
)

COUNTRIES = {country.code: country for country in COUNTRY_LIST}
DATE_FORMATS = {
    "DD-MM-YYYY": "%d-%m-%Y",
    "MM-DD-YYYY": "%m-%d-%Y",
    "YYYY-MM-DD": "%Y-%m-%d",
}
TIMEZONES = tuple(sorted({country.timezone for country in COUNTRY_LIST}))


def country_choices():
    return [
        (country.code, f"{country.flag}  {country.name}")
        for country in sorted(COUNTRY_LIST, key=lambda item: item.name)
    ]


def currency_choices():
    country_by_currency = {}
    for country in COUNTRY_LIST:
        country_by_currency.setdefault(country.default_currency, country.name)
    return [
        (
            currency.code,
            f"{currency.name} ({currency.code}) {currency.symbol} · {country_by_currency.get(currency.code, currency.countries[0])}",
        )
        for currency in CURRENCY_LIST
    ]


def currency_meta_map() -> dict[str, dict[str, object]]:
    return {
        currency.code: {
            "code": currency.code,
            "name": currency.name,
            "symbol": currency.symbol,
            "minor_units": currency.minor_units,
        }
        for currency in CURRENCY_LIST
    }


def country_flag(country_code: str) -> str:
    country = COUNTRIES.get(country_code.upper())
    return country.flag if country else "🌐"