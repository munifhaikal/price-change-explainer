"""Compare this year's costed BOM (SAP CS03 export) with last year's (Old Product Bom sheet).

All numbers are computed here, in code. For each item: old and new line cost, change in MYR
and %, its share of the product's total change, and which suppliers' prices moved, with
every price change of the year and the remark written for it. The AI later only explains
these facts; it never computes them.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from . import costing
from .clean.remarks import judge
from .link import Dataset, Flag

ZERO = Decimal(0)


def _direction(delta: Decimal | None) -> str:
    if delta is None:
        return "unknown"
    return "up" if delta > 0 else "down" if delta < 0 else "same"


def _pct(old: Decimal | None, new: Decimal | None) -> Decimal | None:
    if old in (None, ZERO) or new is None:
        return None
    return ((new - old) / old * 100).quantize(Decimal("0.01"))


@dataclass
class PriceEvent:
    """One dated price change in a price list, with the remark written for it."""
    id: str                       # short id used to cite it, e.g. 'R3'
    supplier: str
    vendor: str | None
    valid_from: date | None
    currency: str | None
    old_price: Decimal | None
    new_price: Decimal | None
    per: int
    pct: Decimal | None
    direction: str
    remark: str                   # exact words from the sheet
    remark_status: str            # 'none', 'vague', 'reason', 'no change', 'suspicious'
    uncertain: bool
    contradicts: bool
    note: str
    pending: bool
    source: dict


@dataclass
class SupplierChange:
    supplier: str
    vendor: str | None
    status: str                   # 'changed', 'unchanged', 'new supplier', 'dropped'
    old: costing.SupplierPrice | None
    new: costing.SupplierPrice | None
    myr_change_per_piece: Decimal | None
    events: list[PriceEvent] = field(default_factory=list)
    price_effect: Decimal | None = None   # MYR per piece from the supplier's own price change
    fx_effect: Decimal | None = None      # MYR per piece from the exchange rate alone


@dataclass
class ItemChange:
    material: str
    description: str
    status: str                   # 'changed', 'unchanged', 'added', 'removed'
    qty_old: Decimal | None
    qty_new: Decimal | None
    unit_old: Decimal | None
    unit_new: Decimal | None
    value_old: Decimal
    value_new: Decimal
    delta: Decimal
    pct: Decimal | None
    share: Decimal | None          # share of the product's total change, in %
    direction: str
    fx_old: dict
    fx_new: dict
    suppliers: list[SupplierChange]
    old_source: dict | None
    new_source: dict | None
    flags: list[Flag] = field(default_factory=list)
    next_year: list[PriceEvent] = field(default_factory=list)

    @property
    def explained(self) -> bool:
        return any(e.remark_status == "reason" for s in self.suppliers for e in s.events)


@dataclass
class ProductComparison:
    product: str
    description: str
    old_date: date | None
    new_date: date | None
    old_total: Decimal
    new_total: Decimal
    delta: Decimal
    pct: Decimal | None
    items: list[ItemChange]
    checks: list[str]
    flags: list[Flag]
    sources: dict

    @property
    def changed_items(self) -> list[ItemChange]:
        return [i for i in self.items if i.status != "unchanged"]


def _events(quotes: list, after: date | None, until: date | None, prefix: list[int]) -> list[PriceEvent]:
    """Price changes dated after `after` and up to `until`, oldest first, with remark verdicts."""
    ordered = sorted((q for q in quotes if q.valid_from), key=lambda q: q.valid_from)
    events = []
    previous: dict[str, object] = {}
    for q in ordered:
        key = costing.supplier_key(q)
        before = previous.get(key)
        if q.price is not None and not q.pending:
            previous[key] = q
        in_window = (after is None or q.valid_from > after) and (until is None or q.valid_from <= until)
        if not in_window:
            continue
        old_price = q.old_price if q.old_price is not None else (before.price if before else None)
        pct = _pct(old_price, q.price)
        direction = _direction(q.price - old_price) if (q.price is not None and old_price is not None) else (
            "new" if before is None and q.price is not None else "unknown")
        verdict = judge(q.remark, direction if direction in ("up", "down", "same") else "unknown")
        if direction == "same" and verdict.status not in ("none", "suspicious"):
            # The price did not move on this date, so this remark cannot explain a change.
            verdict.status, verdict.note = "no change", "price did not change on this date"
        prefix[0] += 1
        events.append(PriceEvent(
            id=f"R{prefix[0]}", supplier=q.supplier_text, vendor=q.vendor, valid_from=q.valid_from,
            currency=q.currency, old_price=old_price, new_price=q.price, per=q.per or 1, pct=pct,
            direction=direction, remark=q.remark, remark_status=verdict.status,
            uncertain=verdict.uncertain, contradicts=verdict.contradicts,
            note=("no reply yet from supplier; " + verdict.note) if q.pending else verdict.note,
            pending=q.pending, source=q.source,
        ))
    return events


def compare_product(ds: Dataset, product: str) -> ProductComparison:
    sap = ds.sap
    new_lines = {l["material"]: l for l in sap.costed.get(product, [])}
    old = ds.old_boms.get(product)
    old_lines = {l.material: l for l in old.lines} if old else {}
    old_date = old.costing_date if old else None
    new_date = sap.costing_date
    new_fx = costing.FxTable(sap.fx)
    old_fx = costing.FxTable([
        {"from": c, "to": "MYR", "valid_from": date(1900, 1, 1), "rate": r} for c, r in (old.fx if old else {}).items()
    ])
    flags = [f for f in ds.flags if f.material is None or f.material in set(new_lines) | set(old_lines)]
    checks: list[str] = []
    counter = [0]
    items: list[ItemChange] = []

    for material in list(new_lines) + [m for m in old_lines if m not in new_lines]:
        nl, ol = new_lines.get(material), old_lines.get(material)
        quotes = ds.quotes(material)
        value_new = nl["value"] if nl else ZERO
        value_old = ol.value if ol and ol.value is not None else ZERO
        delta = value_new - value_old
        status = "added" if ol is None else "removed" if nl is None else ("changed" if delta != 0 else "unchanged")

        old_cost = costing.unit_cost(material, quotes, old_date, old_fx) if old_date else None
        new_cost = costing.unit_cost(material, quotes, new_date, new_fx) if new_date else None
        item_flags = [f for f in ds.flags if f.material == material]
        # Does the price list reproduce SAP's numbers? If not, say so next to the item.
        if nl and new_cost and new_cost.unit_cost != nl["unit_cost"]:
            item_flags.append(Flag(
                "cost_mismatch",
                f"the price lists give a unit cost of {new_cost.unit_cost} but SAP CS03 says {nl['unit_cost']}; "
                f"the price list and SAP disagree, so the reasons below may not cover the whole change",
                material, nl["source"]))
        if ol and old_cost and old_cost.unit_cost != ol.unit_cost:
            item_flags.append(Flag(
                "cost_mismatch_old",
                f"the price lists give last year's unit cost as {old_cost.unit_cost} but the old BOM sheet says {ol.unit_cost}",
                material, ol.source))

        # Supplier by supplier: last year's price vs this year's, and the year's changes.
        old_by = {costing.supplier_key(s.quote): s for s in (old_cost.suppliers if old_cost else [])}
        new_by = {costing.supplier_key(s.quote): s for s in (new_cost.suppliers if new_cost else [])}
        year_events = _events(quotes, old_date, new_date, counter)
        suppliers = []
        for key in list(new_by) + [k for k in old_by if k not in new_by]:
            o, n_ = old_by.get(key), new_by.get(key)
            ref = n_ or o
            s_events = [e for e in year_events if (e.vendor or e.supplier.upper()) == key]
            change = (n_.myr_per_piece - o.myr_per_piece) if (o and n_) else None
            price_effect = fx_effect = None
            if o is None:
                s_status = "new supplier"
            elif n_ is None:
                s_status = "dropped"
            else:
                if o.currency == n_.currency:
                    # split the MYR change: own price change at today's rate + rate change on last year's price
                    price_effect = (n_.price / n_.per - o.price / o.per) * n_.fx_rate
                    fx_effect = (o.price / o.per) * (n_.fx_rate - o.fx_rate)
                if (o.price / o.per, o.currency) != (n_.price / n_.per, n_.currency):
                    s_status = "changed"
                elif change:
                    s_status = "exchange rate only"
                else:
                    s_status = "unchanged"
            vendor = ref.vendor if ref else None
            name = sap.vendors[vendor]["name"] if vendor in sap.vendors else (ref.supplier_text if ref else key)
            suppliers.append(SupplierChange(name, vendor, s_status, o, n_, change, s_events,
                                            price_effect, fx_effect))
        # Pending replies within the year are events too (no price), keep them visible.
        for e in year_events:
            if not any(e in s.events for s in suppliers):
                suppliers.append(SupplierChange(e.supplier, e.vendor, "no price", None, None, None, [e]))

        next_year = _events(quotes, new_date, None, counter) if new_date else []
        description = (nl or {}).get("description") or (ol.description if ol else "")
        items.append(ItemChange(
            material=material, description=description, status=status,
            qty_old=ol.qty if ol else None, qty_new=nl["qty"] if nl else None,
            unit_old=ol.unit_cost if ol else None, unit_new=nl["unit_cost"] if nl else None,
            value_old=value_old, value_new=value_new, delta=delta, pct=_pct(value_old, value_new),
            share=None, direction=_direction(delta),
            fx_old=dict(old.fx) if old else {}, fx_new={c: new_fx.rate(c, new_date)[0] for c in ("USD", "EUR", "CNY")} if new_date else {},
            suppliers=suppliers, old_source=ol.source if ol else None, new_source=nl["source"] if nl else None,
            flags=item_flags, next_year=next_year,
        ))
        if ol and nl and ol.qty != nl["qty"]:
            item_flags.append(Flag("qty_changed", f"quantity changed from {ol.qty} to {nl['qty']}", material))

    old_total = sum((i.value_old for i in items), ZERO)
    new_total = sum((i.value_new for i in items), ZERO)
    delta = new_total - old_total
    for i in items:
        i.share = (i.delta / delta * 100).quantize(Decimal("0.1")) if delta else None
    items.sort(key=lambda i: abs(i.delta), reverse=True)

    # Totals must match the source documents exactly.
    sap_total = sap.costed_totals.get(product)
    checks.append(f"new material cost {new_total} vs SAP CS03 total {sap_total}: "
                  f"{'match' if sap_total == new_total else 'MISMATCH'}")
    if old:
        checks.append(f"old material cost {old_total} vs Old Product Bom total {old.material_total}: "
                      f"{'match' if old.material_total == old_total else 'MISMATCH'}")
    else:
        flags.append(Flag("no_old_bom", f"no Old Product Bom sheet for product {product}"))

    return ProductComparison(
        product=product, description=ds.product_name(product), old_date=old_date, new_date=new_date,
        old_total=old_total, new_total=new_total, delta=delta, pct=_pct(old_total, new_total),
        items=items, checks=checks, flags=flags,
        sources={"old_bom": f"{old.source_file} / {old.sheet}" if old else None,
                 "new_bom": new_lines and next(iter(new_lines.values()))["source"]["file"]},
    )
