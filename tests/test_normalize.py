from datetime import date
from decimal import Decimal

from src.clean import normalize as n


def test_material_codes_lose_leading_zeros():
    assert n.material_code("000000000000100005") == "100005"
    assert n.material_code(" 100005.0 ") == "100005"
    assert n.material_code("ABC") is None


def test_decimal_styles():
    assert n.decimal_value("0,70012") == Decimal("0.70012")
    assert n.decimal_value("7,32-") == Decimal("-7.32")
    assert n.decimal_value("EUR 1.82") == Decimal("1.82")
    assert n.decimal_value("1.234,50") == Decimal("1234.50")
    assert n.decimal_value(0.5931999999999999) == Decimal("0.5932")
    assert n.decimal_value("") is None


def test_sap_numbers_use_dot_for_thousands():
    assert n.sap_number("1.000") == Decimal("1000")
    assert n.sap_number("12,000") == Decimal("12.000")
    assert n.sap_number("61,6005") == Decimal("61.6005")


def test_dates_in_every_format_seen():
    for raw in (46023, "46023", "01.01.2026", "01/01/2026", "01-Jan-26", "20260101"):
        assert n.date_value(raw) == date(2026, 1, 1), raw
    assert n.sap_inverted_date("79739898") == date(2026, 1, 1)


def test_price_unit():
    assert n.price_unit("pc") == 1
    assert n.price_unit(1000) == 1000
    assert n.price_unit("7") is None
