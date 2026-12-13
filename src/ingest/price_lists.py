"""Read the item manager's Excel price lists, whatever their layout.

Four layouts exist today (long "Date/Supplier/Cur/Price/Why", the wide "MASTER PRICE LIST"
with merged supplier blocks, the numbered "Before/After/Remarks" list, and the yearly
sectioned "Eff. Date/Supplier Name/.../Supplier remarks" list). Instead of one reader per
layout, the header row is found by recognising column names, so a new layout that uses
any of the known names is read too.

Every quote keeps its source: file, sheet and Excel row number.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

from ..clean import normalize as n
from ..safe_files import UnsafeFileError
from .excel import Cell, cell_text, open_workbook

# Known header names (compared after name_key: upper case, letters and digits only).
COLUMN_NAMES = {
    "no": {"NO", "NUMBER"},
    "date": {"DATE", "EFFDATE", "EFFECTIVE", "EFFECTIVEDATE", "VALIDFROM"},
    "supplier": {"SUPPLIER", "VENDOR", "SUPPLIERNAME", "VENDORNAME"},
    "origin": {"ORIGIN", "LOCALOS"},
    "currency": {"CUR", "CCY", "CURR", "CURRENCY", "CRCY"},
    "per": {"PER", "UOMQTY", "PRICEUNIT"},
    "old_price": {"OLDPRICE", "BEFORE"},
    "price": {"PRICE", "NEWPRICE", "AFTER", "UNITPRICE", "NETPRICE"},
    "change": {"CHG", "CHANGE"},
    "remark": {"WHY", "REASON", "REASONSUPPLIER", "REMARKS", "REMARK", "SUPPLIERREMARKS"},
    "received": {"DATERECD", "RECV", "RECEIVED", "DATERECEIVED"},
}


@dataclass
class Quote:
    material: str
    supplier_text: str          # exactly as written in the sheet
    origin: str
    currency: str | None
    per: int | None
    price: Decimal | None       # None when the supplier has not replied
    old_price: Decimal | None
    valid_from: date | None
    remark: str                 # exactly as written ('' when blank)
    received: date | None
    pending: bool               # yellow row or no price: "no reply yet"
    source: dict
    issues: list[str] = field(default_factory=list)
    per_from_sheet: bool = True  # False when the layout has no 'Per' column
    vendor: str | None = None    # SAP vendor number, filled in by link.py
    vendor_match: str = ""


@dataclass
class PriceList:
    material: str | None
    description: str
    source_file: str
    sheet: str
    quotes: list[Quote] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)


def _match_header(cells: list[Cell]) -> dict[str, int] | None:
    found: dict[str, int] = {}
    for idx, cell in enumerate(cells):
        key = n.name_key(cell_text(cell))
        if not key:
            raw = cell_text(cell)
            if raw == "%":
                found.setdefault("change", idx)
            continue
        for field_name, names in COLUMN_NAMES.items():
            if key in names and field_name not in found:
                found[field_name] = idx
                break
    if {"supplier", "price"} <= found.keys() and ({"date"} & found.keys()):
        return found
    return None


_CODE = re.compile(r"(?<!\d)(\d{6,18})(?!\d)")


def _material_from_heading(heading_rows: list[list[Cell]]) -> tuple[str | None, str]:
    """Find the item code (and a description) in the rows above the header."""
    code, description = None, ""
    for cells in heading_rows:
        texts = [cell_text(c) for c in cells if cell_text(c)]
        for i, t in enumerate(texts):
            label = n.name_key(t)
            if label in {"PARTNAME", "DESCRIPTION"} and i + 1 < len(texts):
                description = texts[i + 1]
            if code is None:
                m = _CODE.search(t)
                if m and not re.search(r"\d{2}[/.-]\d{2}[/.-]\d{2,4}", t):
                    code = n.material_code(m.group(1))
                    rest = t[m.end():].strip(" -:")
                    if rest and not description and not rest.lower().startswith("supplier"):
                        description = rest
        if not description and texts and texts[0].lower().startswith("price history:"):
            description = texts[0].split(":", 1)[1].strip()
    return code, description


def read_price_list(path: Path) -> PriceList:
    path = Path(path)
    try:
        sheets = open_workbook(path)
    except UnsafeFileError as exc:
        return PriceList(None, "", path.name, "", issues=[str(exc)])

    file_code = None
    m = _CODE.search(path.stem)
    if m:
        file_code = n.material_code(m.group(1))

    for sheet in sheets:
        if sheet.hidden:
            continue
        header_row, columns = None, None
        for row_no in sorted(sheet.rows):
            columns = _match_header(sheet.rows[row_no])
            if columns:
                header_row = row_no
                break
        if header_row is None:
            continue

        heading = [sheet.rows[r] for r in sorted(sheet.rows) if r < header_row]
        code, description = _material_from_heading(heading)
        result = PriceList(code or file_code, description, path.name, sheet.name)
        if code is None:
            result.issues.append(f"{path.name}: item code not found in the sheet; taken from the file name")
        elif file_code and code != file_code:
            result.issues.append(f"{path.name}: sheet says item {code}, file name says {file_code}")

        last_supplier, last_origin = "", ""
        for row_no in sorted(r for r in sheet.rows if r > header_row):
            cells = sheet.rows[row_no]

            def get(name):
                idx = columns.get(name)
                return cells[idx] if idx is not None and idx < len(cells) else None

            texts = [cell_text(c) for c in cells]
            if not any(texts):
                continue
            if texts[0].startswith("---") or (len([t for t in texts if t]) == 1 and not get("price")):
                continue  # year section rows such as '--- 2026 ---'

            raw_date = get("date").value if get("date") else None
            valid_from = n.date_value(raw_date)
            supplier = cell_text(get("supplier"))
            origin = cell_text(get("origin"))
            if supplier:
                last_supplier, last_origin = supplier, origin or last_origin
            elif valid_from is not None:
                # wide layout: the supplier name sits in a merged block above
                supplier, origin = last_supplier, origin or last_origin

            if valid_from is None and not supplier:
                continue  # notes or legends below the table

            source = {"file": path.name, "sheet": sheet.name, "row": row_no}
            quote_issues = []
            price_cell, old_cell = get("price"), get("old_price")
            price = n.decimal_value(price_cell.value) if price_cell else None
            old_price = n.decimal_value(old_cell.value) if old_cell else None
            if price_cell and cell_text(price_cell) and price is None:
                quote_issues.append(f"price '{cell_text(price_cell)}' is not a number")
            if valid_from is None:
                quote_issues.append(f"date '{cell_text(get('date'))}' could not be read")
            per_cell = get("per")
            per = n.price_unit(per_cell.value if per_cell else None)
            if per is None and per_cell is not None:
                quote_issues.append(f"price unit '{cell_text(per_cell)}' not understood; assumed 1")
                per = 1
            cur = n.currency(cell_text(get("currency")))
            if cur is None:
                quote_issues.append("currency missing")
            if any(c.formula for c in cells):
                quote_issues.append("row contains a formula; its saved value was used")
            yellow = any(c.yellow for c in cells)

            result.quotes.append(Quote(
                material=result.material,
                supplier_text=n.text(supplier),
                origin=origin,
                currency=cur,
                per=per,
                price=price,
                old_price=old_price,
                valid_from=valid_from,
                remark=n.text(cell_text(get("remark"))),
                received=n.date_value(get("received").value) if get("received") else None,
                pending=yellow or price is None,
                source=source,
                issues=quote_issues,
                per_from_sheet="per" in columns,
            ))
        return result

    return PriceList(file_code, "", path.name, "", issues=[f"{path.name}: no price table found"])


def read_all(folder: Path) -> list[PriceList]:
    """Read every workbook in the folder (and its subfolders) that holds a price table."""
    lists = []
    for path in sorted(Path(folder).rglob("*.xlsx")):
        if path.name.startswith("~$"):
            continue
        pl = read_price_list(path)
        if pl.quotes or pl.issues:
            lists.append(pl)
    return lists
