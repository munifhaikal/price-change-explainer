"""SAP's costing rule, reproduced in code (all money as Decimal, never float).

Worked out from CS03 and the Old Product Bom sheets:
  * price per piece = price / price unit (per 1, 100 or 1000)
  * converted to MYR at the latest TCURR rate whose valid-from date is on or before the
    costing date
  * unit cost = simple average over every supplier with a price valid on the costing date
    (a supplier's valid price is its latest quote dated on or before the costing date),
    rounded to 5 decimals
  * line value = quantity x the rounded unit cost, rounded to 4 decimals. The legacy
    system does this last rounding in binary floating point, so 0.93595 rounds to 0.9359
    (0.93595 is stored as 0.9359499999...). We copy that one step exactly, so our totals
    match CS03 to the last digit; every other calculation here is exact Decimal maths.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

UNIT_COST_PLACES = Decimal("0.00001")
VALUE_PLACES = Decimal("0.0001")


def round_unit(value: Decimal) -> Decimal:
    return value.quantize(UNIT_COST_PLACES, rounding=ROUND_HALF_UP)


def round_value(value: Decimal) -> Decimal:
    return value.quantize(VALUE_PLACES, rounding=ROUND_HALF_UP)


class FxTable:
    def __init__(self, rates: list[dict], home: str = "MYR"):
        self.home = home
        self.rates = sorted((r for r in rates if r["to"] == home), key=lambda r: r["valid_from"])

    def rate(self, currency: str, on: date) -> tuple[Decimal | None, dict | None]:
        """MYR per 1 unit of currency on that date, and the TCURR row it came from."""
        if currency == self.home:
            return Decimal(1), None
        best = None
        for r in self.rates:
            if r["from"] == currency and r["valid_from"] <= on:
                best = r
        return (best["rate"], best) if best else (None, None)


@dataclass
class SupplierPrice:
    vendor: str | None
    supplier_text: str
    currency: str
    price: Decimal
    per: int
    valid_from: date
    fx_rate: Decimal
    myr_per_piece: Decimal
    quote: object  # the price list Quote, with its source


@dataclass
class UnitCost:
    material: str
    on: date
    unit_cost: Decimal | None
    exact: Decimal | None = None  # unrounded average, used for line values
    suppliers: list[SupplierPrice] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)


def supplier_key(quote) -> str:
    return getattr(quote, "vendor", None) or quote.supplier_text.upper()


def valid_quotes(quotes: list, on: date) -> dict[str, object]:
    """For each supplier, the latest quote with a price dated on or before `on`."""
    latest: dict[str, object] = {}
    for q in quotes:
        if q.price is None or q.pending or q.valid_from is None or q.valid_from > on:
            continue
        key = supplier_key(q)
        if key not in latest or q.valid_from >= latest[key].valid_from:
            latest[key] = q
    return latest


def line_value(qty: Decimal, unit: Decimal | None) -> Decimal | None:
    """qty x unit cost, rounded to 4 places the way the legacy system rounds it."""
    if unit is None or qty is None:
        return None
    return Decimal(repr(round(float(qty) * float(unit), 4))).quantize(VALUE_PLACES)


def unit_cost(material: str, quotes: list, on: date, fx: FxTable) -> UnitCost:
    result = UnitCost(material, on, None)
    for q in valid_quotes(quotes, on).values():
        rate, _ = fx.rate(q.currency, on)
        if rate is None:
            result.issues.append(f"no exchange rate for {q.currency} on {on}")
            continue
        per_piece = q.price / Decimal(q.per or 1)
        result.suppliers.append(SupplierPrice(
            vendor=getattr(q, "vendor", None), supplier_text=q.supplier_text,
            currency=q.currency, price=q.price, per=q.per or 1, valid_from=q.valid_from,
            fx_rate=rate, myr_per_piece=per_piece * rate, quote=q,
        ))
    if result.suppliers:
        total = sum((s.myr_per_piece for s in result.suppliers), Decimal(0))
        result.exact = total / len(result.suppliers)
        result.unit_cost = round_unit(result.exact)
    else:
        result.issues.append(f"no supplier price valid on {on}")
    return result
