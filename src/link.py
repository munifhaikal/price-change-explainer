"""Link everything together: products -> BOM lines -> items -> suppliers -> quotes -> remarks.

Loads the SAP exports and the company's Excel files, matches hand-written supplier names to
SAP vendors, fills gaps the sheets leave (for example a price list without a 'Per' column
takes the price unit SAP holds for that vendor and item), and records every problem as a
flag instead of dropping the row.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .clean.suppliers import SupplierMatcher
from .ingest import old_bom as old_bom_reader
from .ingest import price_lists as price_list_reader
from .ingest import sap_tables


@dataclass
class Flag:
    kind: str          # e.g. 'unmatched_supplier', 'no_reply', 'unreadable_value'
    message: str
    material: str | None = None
    source: dict | None = None


@dataclass
class Dataset:
    sap: sap_tables.SapData
    price_lists: dict[str, price_list_reader.PriceList]   # material -> price list
    old_boms: dict[str, old_bom_reader.OldBom]           # product -> old BOM
    flags: list[Flag] = field(default_factory=list)

    def quotes(self, material: str) -> list:
        pl = self.price_lists.get(material)
        return pl.quotes if pl else []

    def products(self) -> list[str]:
        return sorted(self.sap.costed)

    def product_name(self, product: str) -> str:
        lines = self.sap.costed.get(product) or self.sap.bom.get(product) or []
        return lines[0]["product_description"] if lines else ""


def _classify_workbooks(company_dir: Path):
    """Sort company workbooks into price lists and old BOMs by their content, not their folder."""
    price_files, bom_files = [], []
    for path in sorted(Path(company_dir).rglob("*.xlsx")):
        if path.name.startswith("~$"):
            continue
        ob = old_bom_reader.read_old_bom(path)
        if ob.lines:
            bom_files.append(ob)
            continue
        pl = price_list_reader.read_price_list(path)
        price_files.append(pl)
    return price_files, bom_files


def load(exports_dir: Path, company_dir: Path) -> Dataset:
    sap = sap_tables.load(Path(exports_dir))
    flags = [Flag("export_issue", msg) for msg in sap.issues]

    price_files, bom_files = _classify_workbooks(Path(company_dir))

    # Which vendors SAP knows for each item, and the price unit it holds for each pair.
    item_vendors: dict[str, set[str]] = {}
    sap_per: dict[tuple[str, str], int] = {}
    for pc in sap.price_conditions:
        item_vendors.setdefault(pc["material"], set()).add(pc["vendor"])
        if pc["per"]:
            sap_per[(pc["vendor"], pc["material"])] = pc["per"]
    matcher = SupplierMatcher(sap.vendors, item_vendors)

    price_lists: dict[str, price_list_reader.PriceList] = {}
    for pl in price_files:
        for msg in pl.issues:
            flags.append(Flag("price_list_issue", msg, pl.material))
        if not pl.quotes:
            continue
        if pl.material in price_lists:
            flags.append(Flag("duplicate_price_list",
                              f"item {pl.material} has two price lists; {pl.source_file} ignored",
                              pl.material))
            continue
        if pl.material not in sap.materials:
            flags.append(Flag("unknown_item", f"{pl.source_file}: item {pl.material} is not in SAP (MARA)",
                              pl.material))
        for q in pl.quotes:
            vendor, how = matcher.match(q.supplier_text, q.material)
            q.vendor = vendor
            q.vendor_match = how
            if vendor is None:
                flags.append(Flag("unmatched_supplier",
                                  f"supplier '{q.supplier_text}' ({how})", q.material, q.source))
            elif q.material in item_vendors and vendor not in item_vendors[q.material]:
                flags.append(Flag("supplier_not_in_sap_for_item",
                                  f"{sap.vendors[vendor]['name']} has no SAP price record for item {q.material}",
                                  q.material, q.source))
            # Price lists of the long layout have no 'Per' column; SAP's price unit decides.
            if q.per_from_sheet is False and vendor and (vendor, q.material) in sap_per:
                q.per = sap_per[(vendor, q.material)]
            for msg in q.issues:
                flags.append(Flag("unreadable_value", msg, q.material, q.source))
            if q.pending:
                flags.append(Flag("no_reply", f"{q.supplier_text}: no reply yet for {q.valid_from}"
                                  f" (remark: '{q.remark}')", q.material, q.source))
        price_lists[pl.material] = pl

    old_boms: dict[str, old_bom_reader.OldBom] = {}
    for ob in bom_files:
        for msg in ob.issues:
            flags.append(Flag("old_bom_issue", msg))
        old_boms[ob.product] = ob

    for product, lines in sap.costed.items():
        if product not in old_boms:
            flags.append(Flag("no_old_bom", f"product {product} has no Old Product Bom sheet"))
        for line in lines:
            if line["material"] not in price_lists:
                flags.append(Flag("no_price_list", f"item {line['material']} has no price list",
                                  line["material"], line["source"]))
    flags += _compare_with_sap_prices(sap, price_lists)
    return Dataset(sap, price_lists, old_boms, flags)


def _compare_with_sap_prices(sap, price_lists) -> list[Flag]:
    """Cross-check the Excel price lists against SAP's price records (info records).

    SAP shows prices rounded to 2 decimals, so a difference only counts when the price list
    price, rounded the same way, still differs. Quotes dated after the costing date are
    next year's quotes and are not expected in SAP yet.
    """
    from decimal import ROUND_HALF_UP

    flags: list[Flag] = []
    by_pair: dict[tuple, list[dict]] = {}
    for pc in sap.price_conditions:
        by_pair.setdefault((pc["vendor"], pc["material"]), []).append(pc)
    for material, pl in price_lists.items():
        for q in pl.quotes:
            if q.vendor is None or q.price is None or q.valid_from is None:
                continue
            if sap.costing_date and q.valid_from > sap.costing_date:
                continue  # next year's quote, not expected in SAP yet
            records = by_pair.get((q.vendor, material), [])
            # SAP keeps one record per price; an unchanged price simply stays valid longer.
            pc = next((r for r in records if r["valid_from"] and r["valid_from"] <= q.valid_from
                       and (r["valid_to"] is None or q.valid_from <= r["valid_to"])), None)
            if pc is None:
                flags.append(Flag(
                    "price_not_in_sap",
                    f"{q.supplier_text} quoted {q.currency} {q.price} from {q.valid_from}, but SAP has "
                    f"no price record for this supplier and item on that date",
                    material, q.source))
                continue
            if pc["price"] is None:
                continue
            listed = q.price.quantize(pc["price"], rounding=ROUND_HALF_UP)
            if listed != pc["price"] or (q.currency and pc["currency"] and q.currency != pc["currency"]):
                started = "" if pc["valid_from"] == q.valid_from else (
                    f" (SAP's record started {pc['valid_from']}, so this change may never have been entered)")
                flags.append(Flag(
                    "price_conflict",
                    f"{q.supplier_text} from {q.valid_from}: price list says {q.currency} {q.price}, "
                    f"SAP says {pc['currency']} {pc['price']}{started}. SAP's price is what CS03 costs "
                    f"(SAP {pc['source']['file']} line {pc['source']['row']})",
                    material, q.source))
    return flags
