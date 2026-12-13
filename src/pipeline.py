"""Command line entry: print the comparison table for a product.

    python -m src.pipeline --product 200001
    python -m src.pipeline --list

Folders come from EXPORTS_DIR and COMPANY_DIR (environment or .env), or --exports/--company.
"""
from __future__ import annotations

import argparse
import sys

from . import config
from .compare import compare_product
from .link import load


def fmt(v, places=4):
    return "-" if v is None else f"{v:,.{places}f}"


def print_comparison(c) -> None:
    print(f"\n{c.product}  {c.description}")
    print(f"Material cost {c.old_date} -> {c.new_date}: {fmt(c.old_total)} -> {fmt(c.new_total)} MYR "
          f"({'+' if c.delta >= 0 else ''}{fmt(c.delta)}, {fmt(c.pct, 2)}%)")
    for chk in c.checks:
        print("  check:", chk)
    print(f"\n{'Item':<8}{'Description':<28}{'Old':>10}{'New':>10}{'Change':>10}{'%':>8}{'Share':>8}  Status")
    for i in c.items:
        print(f"{i.material:<8}{i.description[:27]:<28}{fmt(i.value_old):>10}{fmt(i.value_new):>10}"
              f"{fmt(i.delta):>10}{fmt(i.pct, 1):>8}{fmt(i.share, 1):>8}  {i.status}")
    for i in c.changed_items:
        print(f"\n  {i.material} {i.description}: {fmt(i.delta)} MYR ({i.direction})")
        for s in i.suppliers:
            o = f"{s.old.currency} {s.old.price}/{s.old.per}" if s.old else "-"
            n = f"{s.new.currency} {s.new.price}/{s.new.per}" if s.new else "-"
            split = ""
            if s.price_effect is not None and s.fx_effect:
                split = f"  (price {fmt(s.price_effect)}, exchange rate {fmt(s.fx_effect)} MYR/pc)"
            print(f"    {s.supplier:<36} {o:>18} -> {n:<18} {s.status}{split}")
            for e in s.events:
                src = e.source
                print(f"      [{e.id}] {e.valid_from} {e.direction:>5} {fmt(e.pct, 1)}%  "
                      f"\"{e.remark}\"  ({e.note})  <{src['file']}, {src['sheet']}, row {src['row']}>")
        for f in i.flags:
            if f.kind != "no_reply":
                print(f"    ! {f.kind}: {f.message}")
        for e in i.next_year:
            print(f"    2027: {e.supplier} {e.currency} {e.old_price} -> {e.new_price} \"{e.remark}\""
                  f"{' (no reply yet)' if e.pending else ''}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--product")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--exports")
    ap.add_argument("--company")
    ap.add_argument("--ai", action="store_true", help="also ask the AI to explain the change")
    ap.add_argument("--model", help="override LLM_MODEL for this run")
    args = ap.parse_args(argv)
    settings = config.load()
    exports = args.exports or settings.exports_dir
    company = args.company or settings.company_dir
    if not exports or not company:
        print("Set EXPORTS_DIR and COMPANY_DIR (or pass --exports and --company).", file=sys.stderr)
        return 2
    ds = load(exports, company)
    if args.list or not args.product:
        for p in ds.products():
            print(p, ds.product_name(p))
        return 0
    if args.product not in ds.sap.costed:
        print(f"Product {args.product} is not in the SAP costed BOM export.", file=sys.stderr)
        return 1
    comparison = compare_product(ds, args.product)
    print_comparison(comparison)
    if args.ai:
        from .ai.client import AIError, OpenAIClient
        from .ai.explain import explain, fallback
        try:
            client = OpenAIClient(settings.llm_api_key, args.model or settings.llm_model)
            result = explain(comparison, client)
        except AIError as exc:
            result = fallback(comparison, str(exc), exc.kind)
        print_explanation(result)
    return 0


def print_explanation(x) -> None:
    print("\n" + "=" * 78)
    print(f"AI answer ({x.model}, prompt {x.prompt_version})" if x.used_ai else f"No AI answer: {x.error}")
    print(x.summary)
    for t in x.themes:
        ids = ", ".join(c["id"] for c in t["citations"])
        print(f"  * {t['theme']}: {t['explanation']} [{ids}]")
    for it in x.items:
        print(f"\n  {it['item']}: {it['status']}. {it['comment']}")
        for r in it["reasons"]:
            src = r.source or {}
            caution = f"  ({r.problem})" if r.problem else ""
            print(f"    [{r.id}] \"{r.quote}\" - {r.supplier} <{src.get('file')}, {src.get('sheet')}, row {src.get('row')}>{caution}")
    for w in x.warnings:
        print("  ! " + w)
    for r in x.rejected:
        print(f"  x rejected {r.id}: {r.problem}")
    if x.used_ai:
        print(f"\n  tokens in/out {x.input_tokens}/{x.output_tokens}, {x.seconds}s")


if __name__ == "__main__":
    sys.exit(main())
