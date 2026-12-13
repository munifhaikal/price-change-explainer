"""Turn comparison and explanation objects into plain JSON for the page.

Money stays a string (exact Decimal text) so the browser never does float maths on it.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal


def _v(x):
    if isinstance(x, Decimal):
        return format(x, "f")
    if isinstance(x, date):
        return x.isoformat()
    return x


def _price(sp):
    if sp is None:
        return None
    return {"currency": sp.currency, "price": _v(sp.price), "per": sp.per, "fx_rate": _v(sp.fx_rate),
            "myr_per_piece": _v(sp.myr_per_piece.quantize(Decimal("0.00001")))}


def _event(e):
    return {"id": e.id, "supplier": e.supplier, "date": _v(e.valid_from), "currency": e.currency,
            "old_price": _v(e.old_price), "new_price": _v(e.new_price), "per": e.per, "pct": _v(e.pct),
            "direction": e.direction, "remark": e.remark, "remark_status": e.remark_status,
            "uncertain": e.uncertain, "contradicts": e.contradicts, "note": e.note, "pending": e.pending,
            "source": e.source}


def comparison(c) -> dict:
    items = []
    for i in c.items:
        items.append({
            "material": i.material, "description": i.description, "status": i.status,
            "qty_old": _v(i.qty_old), "qty_new": _v(i.qty_new),
            "unit_old": _v(i.unit_old), "unit_new": _v(i.unit_new),
            "value_old": _v(i.value_old), "value_new": _v(i.value_new),
            "delta": _v(i.delta), "pct": _v(i.pct), "share": _v(i.share), "direction": i.direction,
            "old_source": i.old_source, "new_source": i.new_source,
            "suppliers": [{
                "supplier": s.supplier, "vendor": s.vendor, "status": s.status,
                "old": _price(s.old), "new": _price(s.new),
                "price_effect": _v(s.price_effect.quantize(Decimal("0.00001"))) if s.price_effect is not None else None,
                "fx_effect": _v(s.fx_effect.quantize(Decimal("0.00001"))) if s.fx_effect is not None else None,
                "events": [_event(e) for e in s.events],
            } for s in i.suppliers],
            "flags": [{"kind": f.kind, "message": f.message, "source": f.source} for f in i.flags],
            "next_year": [_event(e) for e in i.next_year],
        })
    return {"product": c.product, "description": c.description, "old_date": _v(c.old_date),
            "new_date": _v(c.new_date), "old_total": _v(c.old_total), "new_total": _v(c.new_total),
            "delta": _v(c.delta), "pct": _v(c.pct), "checks": c.checks, "items": items,
            "sources": c.sources}


def explanation(x) -> dict:
    def reason(r):
        return {"id": r.id, "quote": r.quote, "theme": r.theme, "ok": r.ok, "note": r.problem,
                "source": r.source, "supplier": r.supplier}

    return {"product": x.product, "used_ai": x.used_ai, "model": x.model, "prompt_version": x.prompt_version,
            "summary": x.summary, "themes": x.themes,
            "items": [{"item": i["item"], "status": i["status"], "comment": i["comment"],
                       "reasons": [reason(r) for r in i["reasons"]]} for i in x.items],
            "warnings": x.warnings, "rejected": [reason(r) for r in x.rejected],
            "error": x.error, "error_kind": x.error_kind,
            "input_tokens": x.input_tokens, "output_tokens": x.output_tokens, "seconds": x.seconds}
