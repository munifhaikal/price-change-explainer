"""Small, pure functions that turn messy text from the legacy files into clean values.

Every function either returns a clean value or None. None means "could not read this";
the caller decides whether that becomes a flag. Nothing here guesses silently.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

# Excel stores dates as days since 1899-12-30 (the 1900 leap-year bug is baked in).
_EXCEL_EPOCH = date(1899, 12, 30)


def material_code(raw) -> str | None:
    """'000000000000100005', '100005', ' 100005.0 ' -> '100005' (leading zeros removed)."""
    if raw is None:
        return None
    text = str(raw).strip()
    if re.fullmatch(r"\d+\.0+", text):  # Excel turned the code into a float
        text = text.split(".")[0]
    if not text.isdigit():
        return None
    return text.lstrip("0") or "0"


def vendor_code(raw) -> str | None:
    """Vendor numbers use the same rule as material numbers."""
    return material_code(raw)


def text(raw) -> str:
    """Trim and collapse inner whitespace. None becomes ''."""
    if raw is None:
        return ""
    return re.sub(r"\s+", " ", str(raw)).strip()


def name_key(raw) -> str:
    """A comparison key for names: upper case, letters and digits only.

    'Perkasa Industries' and 'PERKASA INDUSTRIES SDN BHD' share the prefix 'PERKASAINDUSTRIES',
    which the supplier matcher uses.
    """
    return re.sub(r"[^A-Z0-9]", "", text(raw).upper())


def decimal_value(raw) -> Decimal | None:
    """Parse a number written in any of the styles found in the files.

    Handles SAP's decimal comma ('0,70012'), thousand separators ('1.234,50' or '1,234.50'),
    a trailing minus ('7,32-'), currency symbols and spaces ('RM 1.20'), and floats that
    Excel stored with binary noise (0.5931999999999999 -> 0.5932, rounded to 10 places).
    """
    if raw is None:
        return None
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, Decimal)):
        return Decimal(raw)
    if isinstance(raw, float):
        return Decimal(repr(raw)).quantize(Decimal("1e-10")).normalize()
    s = str(raw).strip()
    if not s:
        return None
    negative = False
    if s.endswith("-"):
        negative, s = True, s[:-1]
    if s.startswith("-"):
        negative, s = True, s[1:]
    s = re.sub(r"[^\d,.]", "", s)  # drop currency symbols, letters and spaces
    if not s or not re.search(r"\d", s):
        return None
    if "," in s and "." in s:
        # whichever separator comes last is the decimal separator
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".") if s.count(",") == 1 else s.replace(",", "")
    try:
        value = Decimal(s)
    except InvalidOperation:
        return None
    return -value if negative else value


def sap_number(raw) -> Decimal | None:
    """Numbers in SAP list exports use '.' for thousands and ',' for decimals.

    '1.000' is one thousand, '0,70012' is 0.70012, '7,32-' is -7.32. The generic parser
    would read '1.000' as 1, so SAP fields must use this one.
    """
    s = text(raw)
    if not s:
        return None
    return decimal_value(s.replace(".", "").replace(",", ".") if "," in s or s.count(".") else s)


_TEXT_DATE_FORMATS = (
    "%d.%m.%Y",   # SAP: 01.01.2026
    "%d/%m/%Y",   # 01/01/2024
    "%d-%b-%y",   # 01-Oct-25
    "%d-%b-%Y",   # 01-Oct-2025
    "%Y-%m-%d",   # 2026-01-01
    "%Y%m%d",     # 20240101 (SE16)
    "%d %b %Y",
)


def date_value(raw) -> date | None:
    """Parse a date from an Excel serial number, a datetime, or any text format seen."""
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    if isinstance(raw, (int, float, Decimal)) and not isinstance(raw, bool):
        serial = int(raw)
        if 20000 < serial < 80000:  # roughly 1954 to 2119
            return _EXCEL_EPOCH + timedelta(days=serial)
        return None
    s = str(raw).strip()
    if not s:
        return None
    if re.fullmatch(r"\d{5}(\.0+)?", s):
        return date_value(int(float(s)))
    for fmt in _TEXT_DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def sap_inverted_date(raw) -> date | None:
    """TCURR stores dates inverted: 99999999 - yyyymmdd. '79739898' -> 2026-01-01."""
    s = text(raw)
    if not s.isdigit() or len(s) != 8:
        return None
    return date_value(str(99999999 - int(s)))


def price_unit(raw) -> int | None:
    """'Per' column: 1, 100 or 1000. Text such as 'pc', 'EA' or blank means per 1 piece."""
    value = decimal_value(raw)
    if value is None:
        s = text(raw).upper()
        return 1 if s in {"", "PC", "PCS", "EA", "UNIT"} else None
    if value in (1, 10, 100, 1000):
        return int(value)
    return None


def currency(raw) -> str | None:
    """'myr', ' RM ' -> 'MYR'. Returns None for anything that is not a 3-letter code."""
    s = text(raw).upper()
    if s == "RM":
        s = "MYR"
    return s if re.fullmatch(r"[A-Z]{3}", s) else None
