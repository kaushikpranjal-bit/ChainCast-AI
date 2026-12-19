"""Reference data for onboarding: currencies, countries and industries."""

from __future__ import annotations

from .config import settings

# code: (name, symbol, decimal places). The first five are offered first.
FEATURED_CURRENCIES = ("INR", "USD", "GBP", "EUR", "AED")
CURRENCIES: dict[str, tuple[str, str, int]] = {
    "INR": ("Indian rupee", "₹", 2),
    "USD": ("US dollar", "$", 2),
    "GBP": ("British pound", "£", 2),
    "EUR": ("Euro", "€", 2),
    "AED": ("UAE dirham", "AED ", 2),
    "AUD": ("Australian dollar", "A$", 2),
    "BDT": ("Bangladeshi taka", "৳", 2),
    "BHD": ("Bahraini dinar", "BHD ", 3),
    "BRL": ("Brazilian real", "R$", 2),
    "CAD": ("Canadian dollar", "CA$", 2),
    "CHF": ("Swiss franc", "CHF ", 2),
    "CNY": ("Chinese yuan", "CN¥", 2),
    "DKK": ("Danish krone", "DKK ", 2),
    "EGP": ("Egyptian pound", "EGP ", 2),
    "GHS": ("Ghanaian cedi", "GH₵", 2),
    "HKD": ("Hong Kong dollar", "HK$", 2),
    "IDR": ("Indonesian rupiah", "Rp ", 2),
    "JPY": ("Japanese yen", "¥", 0),
    "KES": ("Kenyan shilling", "KSh ", 2),
    "KRW": ("South Korean won", "₩", 0),
    "KWD": ("Kuwaiti dinar", "KWD ", 3),
    "LKR": ("Sri Lankan rupee", "LKR ", 2),
    "MXN": ("Mexican peso", "MX$", 2),
    "MYR": ("Malaysian ringgit", "RM ", 2),
    "NGN": ("Nigerian naira", "₦", 2),
    "NOK": ("Norwegian krone", "NOK ", 2),
    "NPR": ("Nepalese rupee", "NPR ", 2),
    "NZD": ("New Zealand dollar", "NZ$", 2),
    "OMR": ("Omani rial", "OMR ", 3),
    "PHP": ("Philippine peso", "₱", 2),
    "PKR": ("Pakistani rupee", "PKR ", 2),
    "PLN": ("Polish złoty", "PLN ", 2),
    "QAR": ("Qatari riyal", "QAR ", 2),
    "SAR": ("Saudi riyal", "SAR ", 2),
    "SEK": ("Swedish krona", "SEK ", 2),
    "SGD": ("Singapore dollar", "S$", 2),
    "THB": ("Thai baht", "฿", 2),
    "TRY": ("Turkish lira", "₺", 2),
    "TZS": ("Tanzanian shilling", "TSh ", 2),
    "UGX": ("Ugandan shilling", "USh ", 0),
    "VND": ("Vietnamese dong", "₫", 0),
    "ZAR": ("South African rand", "R ", 2),
}

# ISO 3166 alpha-2: (name, default currency).
COUNTRIES: dict[str, tuple[str, str]] = {
    "IN": ("India", "INR"), "US": ("United States", "USD"), "GB": ("United Kingdom", "GBP"),
    "AE": ("United Arab Emirates", "AED"), "DE": ("Germany", "EUR"), "FR": ("France", "EUR"),
    "IE": ("Ireland", "EUR"), "IT": ("Italy", "EUR"), "ES": ("Spain", "EUR"), "NL": ("Netherlands", "EUR"),
    "BE": ("Belgium", "EUR"), "PT": ("Portugal", "EUR"), "AT": ("Austria", "EUR"), "FI": ("Finland", "EUR"),
    "GR": ("Greece", "EUR"), "AU": ("Australia", "AUD"), "BD": ("Bangladesh", "BDT"), "BH": ("Bahrain", "BHD"),
    "BR": ("Brazil", "BRL"), "CA": ("Canada", "CAD"), "CH": ("Switzerland", "CHF"), "CN": ("China", "CNY"),
    "DK": ("Denmark", "DKK"), "EG": ("Egypt", "EGP"), "GH": ("Ghana", "GHS"), "HK": ("Hong Kong", "HKD"),
    "ID": ("Indonesia", "IDR"), "JP": ("Japan", "JPY"), "KE": ("Kenya", "KES"), "KR": ("South Korea", "KRW"),
    "KW": ("Kuwait", "KWD"), "LK": ("Sri Lanka", "LKR"), "MX": ("Mexico", "MXN"), "MY": ("Malaysia", "MYR"),
    "NG": ("Nigeria", "NGN"), "NO": ("Norway", "NOK"), "NP": ("Nepal", "NPR"), "NZ": ("New Zealand", "NZD"),
    "OM": ("Oman", "OMR"), "PH": ("Philippines", "PHP"), "PK": ("Pakistan", "PKR"), "PL": ("Poland", "PLN"),
    "QA": ("Qatar", "QAR"), "SA": ("Saudi Arabia", "SAR"), "SE": ("Sweden", "SEK"), "SG": ("Singapore", "SGD"),
    "TH": ("Thailand", "THB"), "TR": ("Turkey", "TRY"), "TZ": ("Tanzania", "TZS"), "UG": ("Uganda", "UGX"),
    "VN": ("Vietnam", "VND"), "ZA": ("South Africa", "ZAR"),
}

INDUSTRIES = (
    "Retail shop",
    "Grocery and convenience",
    "Electronics",
    "Fashion and apparel",
    "Pharmacy and health",
    "Hardware and building supplies",
    "Restaurant and food service",
    "Wholesale and distribution",
    "Manufacturing",
    "Online store",
    "Other",
)


def currency_codes() -> list[str]:
    """Every currency a business may choose: built-in plus configured extras."""
    extra = [c.strip().upper() for c in settings.extra_currencies]
    extra = [c for c in extra if len(c) == 3 and c.isalpha() and c not in CURRENCIES]
    return list(FEATURED_CURRENCIES) + sorted(c for c in CURRENCIES if c not in FEATURED_CURRENCIES) + extra


def currency_info(code: str) -> dict:
    name, symbol, decimals = CURRENCIES.get(code, (code, f"{code} ", 2))
    return {"code": code, "name": name, "symbol": symbol, "decimals": decimals,
            "featured": code in FEATURED_CURRENCIES}


def _group(whole: str, indian: bool) -> str:
    if not indian or len(whole) <= 3:
        return f"{int(whole):,}"
    head, tail = whole[:-3], whole[-3:]
    pairs = []
    while len(head) > 2:
        pairs.insert(0, head[-2:])
        head = head[:-2]
    if head:
        pairs.insert(0, head)
    return ",".join(pairs + [tail])


def format_money(value: float, code: str = "USD", precise: bool | None = None) -> str:
    """Server-side money text for insights and assistant answers.

    Whole units for amounts of 100 or more; INR uses lakh grouping (12,34,567).
    """
    info = currency_info(code)
    decimals = info["decimals"] if (precise if precise is not None else abs(value) < 100) else 0
    sign = "-" if value < 0 else ""
    text = f"{abs(value):.{decimals}f}"
    whole, _, frac = text.partition(".")
    grouped = _group(whole, code == "INR")
    return f"{sign}{info['symbol']}{grouped}{'.' + frac if frac else ''}"
