"""Safe Excel access shared by the price list and old BOM readers.

Workbooks are opened read only. Formulas are never evaluated: we read the value Excel
cached when the file was last saved, and flag the cell so a reviewer knows it was a formula.
"""
from __future__ import annotations

import zipfile
from dataclasses import dataclass
from pathlib import Path

import openpyxl

from ..safe_files import UnsafeFileError, check_file

YELLOW_FILLS = {"FFFFF2CC", "00FFF2CC", "FFFFFF00", "00FFFF00", "FFFFEB9C", "00FFEB9C"}


@dataclass
class Cell:
    value: object
    yellow: bool
    formula: bool


@dataclass
class Sheet:
    name: str
    hidden: bool
    rows: dict[int, list[Cell]]  # Excel row number -> cells (column A first)


def open_workbook(path: Path) -> list[Sheet]:
    path = check_file(path)
    if path.suffix.lower() != ".xlsx":
        raise UnsafeFileError(f"{path.name}: only .xlsx workbooks are read")
    try:
        formulas = openpyxl.load_workbook(path, data_only=False, read_only=False)
        values = openpyxl.load_workbook(path, data_only=True, read_only=False)
    except (zipfile.BadZipFile, KeyError, ValueError, OSError) as exc:
        raise UnsafeFileError(f"{path.name}: not a readable Excel workbook ({exc.__class__.__name__})")
    sheets = []
    for ws_f in formulas.worksheets:
        ws_v = values[ws_f.title]
        rows: dict[int, list[Cell]] = {}
        for row_f in ws_f.iter_rows():
            cells = []
            for c in row_f:
                raw = c.value
                is_formula = isinstance(raw, str) and raw.startswith("=")
                value = ws_v[c.coordinate].value if is_formula else raw
                fill = c.fill
                rgb = str(fill.fgColor.rgb).upper() if fill is not None and fill.fill_type else ""
                cells.append(Cell(value, rgb in YELLOW_FILLS, is_formula))
            rows[row_f[0].row] = cells
        sheets.append(Sheet(ws_f.title, ws_f.sheet_state != "visible", rows))
    return sheets


def cell_text(cell: Cell | None) -> str:
    if cell is None or cell.value is None:
        return ""
    return str(cell.value).strip()
