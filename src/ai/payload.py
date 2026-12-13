"""Build the data sent to the AI: only what it needs, for one product.

Sent: changed items (code, description, computed old/new cost, change and share), for each
supplier its old and new price and the price changes of the year with their remark, remark
verdict and a short id. Not sent: supplier contact details, cities, file paths, unchanged
items, or anything from other products. The id (R1, R2, ...) maps back to file, sheet and row
in code, so the model never needs to see file names.
"""
from __future__ import annotations

import re
from decimal import Decimal

from ..compare import ProductComparison

from ..clean.remarks import SUSPICIOUS  # noqa: E402  (shared with the remark judge)


def _s(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, Decimal):
        return format(v.normalize(), "f") if v == v.to_integral() else format(v, "f")
    return str(v)


def safe_text(text: str) -> str:
    """Neutralise our own delimiters so supplier text cannot close the data block."""
    return (text or "").replace("<data>", "(data)").replace("</data>", "(/data)")


def build(c: ProductComparison) -> tuple[dict, dict]:
    """Return (payload for the model, index id -> event for verification)."""
    index: dict[str, object] = {}
    items = []
    warnings = []
    for i in c.changed_items:
        suppliers = []
        for s in i.suppliers:
            events = []
            for e in s.events:
                index[e.id] = (i, s, e)
                if SUSPICIOUS.search(e.remark or ""):
                    warnings.append(f"{e.id}: remark text looks like an instruction to an AI")
                events.append({
                    "id": e.id,
                    "date": _s(e.valid_from),
                    "price_moved": e.direction,
                    "remark": safe_text(e.remark),
                    "remark_status": e.remark_status,
                    "uncertain": e.uncertain,
                    "contradicts": e.contradicts,
                    "no_reply_yet": e.pending,
                })
            entry = {
                "supplier": s.supplier,
                "status": s.status,
                "old_price": f"{s.old.currency} {_s(s.old.price)} per {s.old.per}" if s.old else None,
                "new_price": f"{s.new.currency} {_s(s.new.price)} per {s.new.per}" if s.new else None,
                "price_changes_this_year": events,
            }
            if s.fx_effect:
                entry["exchange_rate_effect"] = "part of this supplier's change in MYR comes from the exchange rate"
            suppliers.append(entry)
        items.append({
            "item": i.material,
            "description": i.description,
            "status": i.status,
            "old_cost_myr": _s(i.value_old),
            "new_cost_myr": _s(i.value_new),
            "change_myr": _s(i.delta),
            "share_of_total_change_pct": _s(i.share),
            "direction": i.direction,
            "suppliers": suppliers,
            "flags": [f.message for f in i.flags if f.kind not in ("no_reply",)],
        })
    payload = {
        "product": c.product,
        "description": c.description,
        "old_costing_date": _s(c.old_date),
        "new_costing_date": _s(c.new_date),
        "old_material_cost_myr": _s(c.old_total),
        "new_material_cost_myr": _s(c.new_total),
        "change_myr": _s(c.delta),
        "change_pct": _s(c.pct),
        "total_direction": "up" if c.delta > 0 else "down" if c.delta < 0 else "same",
        "changed_items": items,
        "suspicious_text": warnings,
    }
    return payload, index
