"""Read the frozen 'Old Product Bom' costing sheets (last year's BOM cost).

Layout: a heading block (product, costing date), a header row ('Item', 'Part No', ...),
category blocks with one row per BOM line followed by one row per extra supplier (the
item columns are merged and blank), sub-total rows, then total, labour and overhead rows.
Columns are found by header name. Each line keeps its file, sheet and row.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

from ..clean import normalize as n
from ..safe_files import UnsafeFileError
from .excel import cell_text, open_workbook

COLUMN_NAMES = {
    "item_no": {"ITEM"},
    "material": {"PARTNO", "PARTNUMBER", "MATERIAL", "COMPONENT"},
    "description": {"PARTDESCRIPTION", "DESCRIPTION"},
    "qty": {"QTY", "QUANTITY"},
    "uom": {"UOM"},
    "supplier": {"SUPPLIER", "VENDOR"},
    "origin": {"ORIGIN"},
    "currency": {"CUR", "CCY", "CURRENCY"},
    "price": {"PRICE"},
    "per": {"PER"},
    "myr_per_piece": {"MYRUNIT"},
    "unit_cost": {"UNITCOSTAVG", "UNITCOST"},
    "value": {"EXTCOST", "VALUE"},
}


@dataclass
class OldSupplierRow:
    supplier_text: str
    currency: str | None
    price: Decimal | None
    per: int | None
    myr_per_piece: Decimal | None
    source: dict


@dataclass
class OldLine:
    item_no: str
    material: str | None
    description: str
    qty: Decimal | None
    uom: str
    unit_cost: Decimal | None
    value: Decimal | None
    category: str
    suppliers: list[OldSupplierRow]
    source: dict


@dataclass
class OldBom:
    product: str | None
    description: str
    costing_date: date | None
    source_file: str
    sheet: str
    lines: list[OldLine] = field(default_factory=list)
    totals: dict[str, Decimal] = field(default_factory=dict)  # label -> amount
    fx: dict[str, Decimal] = field(default_factory=dict)
    issues: list[str] = field(default_factory=list)

    @property
    def material_total(self) -> Decimal | None:
        for label, amount in self.totals.items():
            if "MATERIAL" in label.upper() and "TOTAL" in label.upper():
                return amount
        return None


def _header(cells) -> dict[str, int] | None:
    found = {}
    for idx, c in enumerate(cells):
        key = n.name_key(cell_text(c))
        for name, keys in COLUMN_NAMES.items():
            if key in keys and name not in found:
                found[name] = idx
                break
    return found if {"material", "supplier", "value"} <= found.keys() else None


def read_old_bom(path: Path) -> OldBom:
    path = Path(path)
    try:
        sheets = open_workbook(path)
    except UnsafeFileError as exc:
        return OldBom(None, "", None, path.name, "", issues=[str(exc)])

    m = re.search(r"(?<!\d)(\d{6,18})(?!\d)", path.stem)
    file_product = n.material_code(m.group(1)) if m else None
    result = None

    for sheet in sheets:
        if sheet.hidden:
            continue
        header_row = cols = None
        for r in sorted(sheet.rows):
            cols = _header(sheet.rows[r])
            if cols:
                header_row = r
                break
        if header_row is None:
            continue

        product, description, costing_date = None, "", None
        for r in sorted(x for x in sheet.rows if x < header_row):
            texts = [cell_text(c) for c in sheet.rows[r]]
            cells = sheet.rows[r]
            for i, t in enumerate(texts):
                key = n.name_key(t)
                nxt = next((texts[j] for j in range(i + 1, len(texts)) if texts[j]), "")
                if key == "PRODUCT" and nxt:
                    product = n.material_code(nxt)
                    rest = [x for x in texts[i + 1:] if x]
                    description = rest[1] if len(rest) > 1 else ""
                if key.startswith("COSTINGDATE"):
                    j = next((j for j in range(i + 1, len(cells)) if cells[j].value is not None), None)
                    if j is not None:
                        costing_date = n.date_value(cells[j].value)
        result = OldBom(product or file_product, description, costing_date, path.name, sheet.name)
        if product and file_product and product != file_product:
            result.issues.append(f"{path.name}: sheet says product {product}, file name says {file_product}")
        if costing_date is None:
            result.issues.append(f"{path.name}: costing date not found")

        def get(cells, name):
            idx = cols.get(name)
            return cells[idx] if idx is not None and idx < len(cells) else None

        category = ""
        current: OldLine | None = None
        for r in sorted(x for x in sheet.rows if x > header_row):
            cells = sheet.rows[r]
            texts = [cell_text(c) for c in cells]
            if not any(texts):
                continue
            src = {"file": path.name, "sheet": sheet.name, "row": r}
            supplier = cell_text(get(cells, "supplier"))
            material = n.material_code(cell_text(get(cells, "material")))
            first = texts[0]
            if not supplier and not material:
                amount_cell = get(cells, "value")
                amount = n.decimal_value(amount_cell.value) if amount_cell else None
                if amount is not None and first:
                    result.totals[first] = amount
                elif first and len([t for t in texts if t]) == 1 and not first.startswith(("Unit cost", "Note")):
                    category = first.title()
                current = None if amount is not None else current
                continue
            srow = OldSupplierRow(
                supplier_text=n.text(supplier),
                currency=n.currency(cell_text(get(cells, "currency"))),
                price=n.decimal_value(get(cells, "price").value) if get(cells, "price") else None,
                per=n.price_unit(get(cells, "per").value) if get(cells, "per") else None,
                myr_per_piece=n.decimal_value(get(cells, "myr_per_piece").value) if get(cells, "myr_per_piece") else None,
                source=src,
            )
            if material:
                current = OldLine(
                    item_no=first,
                    material=material,
                    description=cell_text(get(cells, "description")),
                    qty=n.decimal_value(get(cells, "qty").value) if get(cells, "qty") else None,
                    uom=cell_text(get(cells, "uom")),
                    unit_cost=n.decimal_value(get(cells, "unit_cost").value) if get(cells, "unit_cost") else None,
                    value=n.decimal_value(get(cells, "value").value) if get(cells, "value") else None,
                    category=category,
                    suppliers=[srow],
                    source=src,
                )
                result.lines.append(current)
            elif current is not None:
                current.suppliers.append(srow)
            else:
                result.issues.append(f"{path.name} row {r}: supplier row without a BOM line, skipped")
        break

    if result is None:
        return OldBom(file_product, "", None, path.name, "", issues=[f"{path.name}: no costing table found"])

    for sheet in sheets:  # exchange rates used for the frozen costing
        if "FX" in sheet.name.upper() or "RATE" in sheet.name.upper():
            for r in sorted(sheet.rows):
                texts = [cell_text(c) for c in sheet.rows[r]]
                cur = n.currency(texts[0]) if texts else None
                rate = n.decimal_value(sheet.rows[r][1].value) if len(sheet.rows[r]) > 1 else None
                if cur and rate is not None:
                    result.fx[cur] = rate
    return result


def read_all(folder: Path) -> list[OldBom]:
    return [read_old_bom(p) for p in sorted(Path(folder).rglob("*.xlsx")) if not p.name.startswith("~$")]
