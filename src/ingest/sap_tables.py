"""Turn the raw SAP export rows into tidy, typed records with provenance."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

from ..clean import normalize as n
from . import sap


@dataclass
class SapData:
    materials: dict[str, dict] = field(default_factory=dict)   # material -> MARA record
    vendors: dict[str, dict] = field(default_factory=dict)     # vendor -> LFA1 record
    fx: list[dict] = field(default_factory=list)                # TCURR rates
    bom: dict[str, list[dict]] = field(default_factory=dict)    # product -> BOM lines
    costed: dict[str, list[dict]] = field(default_factory=dict) # product -> CS03 lines
    costed_totals: dict[str, Decimal] = field(default_factory=dict)
    costing_date: date | None = None
    price_conditions: list[dict] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)


def load(exports_dir: Path) -> SapData:
    data = SapData()
    files = sap.find_exports(Path(exports_dir))
    for needed in ("bom", "costed_bom", "price_conditions", "se16:MARA", "se16:LFA1", "se16:TCURR"):
        if needed not in files:
            data.issues.append(f"missing export: {needed}")

    if "se16:MARA" in files:
        res = sap.read_se16(files["se16:MARA"])
        data.issues += res.issues
        for r in res.rows:
            code = n.material_code(sap.col(r, "MATNR"))
            if code:
                data.materials[code] = {
                    "material": code,
                    "type": n.text(sap.col(r, "MTART")),
                    "group": n.text(sap.col(r, "MATKL")),
                    "description": n.text(sap.col(r, "MAKTX")),
                    "uom": n.text(sap.col(r, "MEINS")),
                    "source": r.source(),
                }

    if "se16:LFA1" in files:
        res = sap.read_se16(files["se16:LFA1"])
        data.issues += res.issues
        for r in res.rows:
            code = n.vendor_code(sap.col(r, "LIFNR"))
            if code:
                data.vendors[code] = {
                    "vendor": code,
                    "name": n.text(sap.col(r, "NAME1")),
                    "country": n.text(sap.col(r, "LAND1")),
                    "city": n.text(sap.col(r, "ORT01")),
                    "currency": n.currency(sap.col(r, "WAERS")),
                    "source": r.source(),
                }

    if "se16:TCURR" in files:
        res = sap.read_se16(files["se16:TCURR"])
        data.issues += res.issues
        for r in res.rows:
            rate = n.decimal_value(sap.col(r, "UKURS"))
            ffact = n.decimal_value(sap.col(r, "FFACT")) or Decimal(1)
            tfact = n.decimal_value(sap.col(r, "TFACT")) or Decimal(1)
            valid = n.sap_inverted_date(sap.col(r, "GDATU"))
            if rate is None or valid is None:
                data.issues.append(f"{r.source_file} line {r.row_number}: unreadable rate, skipped")
                continue
            data.fx.append({
                "from": n.currency(sap.col(r, "FCURR")),
                "to": n.currency(sap.col(r, "TCURR")),
                "valid_from": valid,
                "rate": rate * tfact / ffact,
                "source": r.source(),
            })

    if "bom" in files:
        res = sap.read_report(files["bom"])
        data.issues += res.issues
        for r in res.rows:
            product = n.material_code(sap.col(r, "Product"))
            data.bom.setdefault(product, []).append({
                "product": product,
                "product_description": n.text(sap.col(r, "Product description")),
                "item_no": n.text(sap.col(r, "Item")),
                "material": n.material_code(sap.col(r, "Component")),
                "description": n.text(sap.col(r, "Component description")),
                "qty": n.sap_number(sap.col(r, "Qty")),
                "uom": n.text(sap.col(r, "UoM")),
                "valid_from": n.date_value(sap.col(r, "Valid from")),
                "source": r.source(),
            })

    if "costed_bom" in files:
        path = files["costed_bom"]
        res = sap.read_report(path)
        data.issues += res.issues
        data.costing_date = _costing_date(path)
        for r in res.rows:
            product = n.material_code(sap.col(r, "Product"))
            data.costed.setdefault(product, []).append({
                "product": product,
                "product_description": n.text(sap.col(r, "Product description")),
                "item_no": n.text(sap.col(r, "Item")),
                "material": n.material_code(sap.col(r, "Component")),
                "description": n.text(sap.col(r, "Component description")),
                "qty": n.sap_number(sap.col(r, "Qty")),
                "uom": n.text(sap.col(r, "UoM")),
                "unit_cost": n.sap_number(sap.col(r, "Unit cost")),
                "value": n.sap_number(sap.col(r, "Value")),
                "currency": n.currency(sap.col(r, "Crcy")),
                "source": r.source(),
            })
        for f in res.footer:
            cells = [c for c in f.values.values()]
            label = next((c for c in cells if "Material cost" in c), "")
            if label:
                product = n.material_code(label.split()[-1].rstrip(":"))
                amounts = [n.sap_number(c) for c in cells[5:] if n.sap_number(c) is not None]
                if product and amounts:
                    data.costed_totals[product] = amounts[0]

    if "price_conditions" in files:
        res = sap.read_report(files["price_conditions"])
        data.issues += res.issues
        for r in res.rows:
            data.price_conditions.append({
                "vendor": n.vendor_code(sap.col(r, "Vendor")),
                "vendor_name": n.text(sap.col(r, "Vendor name")),
                "material": n.material_code(sap.col(r, "Material")),
                "price": n.sap_number(sap.col(r, "Net price")),
                "currency": n.currency(sap.col(r, "Crcy")),
                "per": n.price_unit(n.sap_number(sap.col(r, "Per"))),
                "valid_from": n.date_value(sap.col(r, "Valid from")),
                "valid_to": n.date_value(sap.col(r, "Valid to")),
                "source": r.source(),
            })
    return data


def _costing_date(path: Path) -> date | None:
    """Find 'Costing date: 01.12.2026' in the report heading."""
    from ..safe_files import read_text
    import re

    m = re.search(r"Costing date:\s*([\d.]+)", read_text(path)[:600])
    return n.date_value(m.group(1)) if m else None
