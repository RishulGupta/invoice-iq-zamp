"""Validation helpers for banking (IBAN), tax identifiers (EIN/VAT), and currency."""

from __future__ import annotations

import re

# ISO 3166-1 alpha-2 expected IBAN lengths
IBAN_LENGTHS: dict[str, int] = {
    "AL": 28, "AD": 24, "AT": 20, "AZ": 28, "BH": 22, "BE": 16, "BA": 20, "BR": 29,
    "BG": 22, "CR": 22, "HR": 21, "CY": 28, "CZ": 24, "DK": 18, "DO": 28, "EE": 20,
    "FO": 18, "FI": 18, "FR": 27, "GE": 22, "DE": 22, "GI": 23, "GR": 27, "GL": 18,
    "GT": 28, "HU": 28, "IS": 26, "IE": 22, "IL": 23, "IT": 27, "JO": 30, "KZ": 20,
    "XK": 20, "KW": 30, "LV": 21, "LB": 28, "LI": 21, "LT": 20, "LU": 20, "MK": 19,
    "MT": 31, "MR": 27, "MU": 30, "MD": 24, "MC": 27, "ME": 22, "NL": 18, "NO": 15,
    "PK": 24, "PS": 29, "PL": 28, "PT": 25, "QA": 29, "RO": 24, "SM": 27, "SA": 24,
    "RS": 22, "SK": 24, "SI": 19, "ES": 24, "SE": 24, "CH": 21, "TN": 24, "TR": 26,
    "AE": 23, "GB": 22, "VG": 24,
}

_US_EIN_RE = re.compile(r"^\d{2}-?\d{7}$")
_EU_VAT_RE = re.compile(r"^[A-Z]{2}[0-9A-Z+*]{2,12}$")
_ISO_CURRENCIES = {
    "USD", "EUR", "GBP", "CAD", "AUD", "JPY", "CHF", "CNY", "INR", "MXN", "BRL", "SGD", "HKD", "NZD", "SEK", "NOK"
}


def validate_iban(iban: str | None) -> tuple[bool, str | None]:
    """Validate an International Bank Account Number using ISO 7064 / MOD-97.

    Returns (is_valid, error_reason).
    """
    if not iban:
        return False, "Missing IBAN"
    
    clean = re.sub(r"[\s\-]", "", iban.upper())
    if len(clean) < 5:
        return False, "IBAN too short"
    
    country = clean[:2]
    if not country.isalpha():
        return False, "Invalid country code in IBAN"
    
    expected_len = IBAN_LENGTHS.get(country)
    if expected_len and len(clean) != expected_len:
        return False, f"Invalid IBAN length for {country} (expected {expected_len}, got {len(clean)})"
    
    # ISO 7064 MOD-97: move 4 initial characters to end and substitute letters with digits (A=10..Z=35)
    rearranged = clean[4:] + clean[:4]
    digits: list[str] = []
    for ch in rearranged:
        if ch.isdigit():
            digits.append(ch)
        elif ch.isalpha():
            digits.append(str(ord(ch) - ord("A") + 10))
        else:
            return False, f"Invalid character '{ch}' in IBAN"
    
    num_str = "".join(digits)
    try:
        mod97 = int(num_str) % 97
    except ValueError:
        return False, "Malformed IBAN digits"
    
    if mod97 != 1:
        return False, f"IBAN failed checksum (remainder {mod97})"
    
    return True, None


EU_VAT_PREFIXES = {
    "AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "HR", "HU", "IE",
    "IT", "LT", "LU", "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK", "EL", "XI", "GB"
}


def validate_tax_id(tax_id: str | None, country: str = "US") -> tuple[bool, str | None]:
    """Validate tax identifier format (US EIN / SSN or EU VAT)."""
    if not tax_id:
        return False, "Missing tax ID"
    
    clean = tax_id.strip().upper()
    if country == "US":
        if _US_EIN_RE.match(clean):
            return True, None
        return False, "Invalid US EIN format (expected XX-XXXXXXX or 9 digits)"
    
    if len(clean) >= 4 and clean[:2] in EU_VAT_PREFIXES and _EU_VAT_RE.match(clean):
        return True, None
    return False, "Invalid VAT/tax ID format"


def validate_currency_code(code: str | None) -> bool:
    """Return True if code is a known ISO currency code."""
    if not code:
        return False
    return code.strip().upper() in _ISO_CURRENCIES
