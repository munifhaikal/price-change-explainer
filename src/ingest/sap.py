"""Readers for the SAP export files (the only legacy integration allowed).

Files are recognised by their content (the report title or SE16 table name), not by their
file name, and columns are found by their header text, not by position. Each row keeps its
provenance: source file, sheet ('' for text files) and the 1-based line number.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from pathlib import Path

from ..clean import normalize as n
from ..safe_files import UnsafeFileError, read_text

REPORT_TITLES = {
    "bill of material listing": "bom",
    "costed bill of material": "costed_bom",
    "info record price conditions": "price_conditions",
}


@dataclass
class Row:
    values: dict
    source_file: str
    row_number: int
    sheet: str = ""

    def source(self) -> dict:
        return {"file": self.source_file, "sheet": self.sheet, "row": self.row_number}


@dataclass
class ReadResult:
    kind: str
    rows: list[Row] = field(default_factory=list)
    footer: list[Row] = field(default_factory=list)  # '*' subtotal lines, kept for checks
    issues: list[str] = field(default_factory=list)


def classify(path: Path) -> str | None:
    """Return 'bom', 'costed_bom', 'price_conditions', 'se16:<TABLE>' or None."""
    try:
        head = read_text(path)[:400]
    except UnsafeFileError:
        return None
    first = head.lstrip().splitlines()[0].lower() if head.strip() else ""
    for title, kind in REPORT_TITLES.items():
        if first.startswith(title):
            return kind
    if first.startswith("table:"):
        return "se16:" + first.split(":", 1)[1].strip().upper()
    return None


def find_exports(folder: Path) -> dict[str, Path]:
    """Map each recognised kind to its file in the folder. Unknown files are ignored."""
    found: dict[str, Path] = {}
    for path in sorted(Path(folder).iterdir()):
        if path.suffix.lower() in {".csv", ".txt"} and path.is_file():
            kind = classify(path)
            if kind and kind not in found:
                found[kind] = path
    return found


def _is_dash_line(cells: list[str]) -> bool:
    joined = "".join(cells).strip()
    return bool(joined) and set(joined) <= {"-"}


def read_report(path: Path) -> ReadResult:
    """Read a paged SAP list report (';' separated, header repeated on every page)."""
    path = Path(path)
    kind = classify(path) or "unknown"
    result = ReadResult(kind=kind)
    header: list[str] | None = None
    reader = csv.reader(io.StringIO(read_text(path)), delimiter=";")
    for line_no, cells in enumerate(reader, start=1):
        cells = [c.strip() for c in cells]
        if not any(cells) or _is_dash_line(cells):
            continue
        first = cells[0]
        # A header line: its first cell is a column name and the line has several names.
        if first and not first[0].isdigit() and first != "*" and not first.startswith("**"):
            names = [c for c in cells if c]
            if len(names) >= 5 and all(not c[0].isdigit() for c in names):
                header = [n.text(c) for c in cells]
                continue
            continue  # report title, plant line, run date line
        if first.startswith("*"):
            result.footer.append(Row(dict(enumerate(cells)), path.name, line_no))
            continue
        if header is None:
            result.issues.append(f"{path.name} line {line_no}: data before any header, skipped")
            continue
        if len(cells) != len(header):
            result.issues.append(
                f"{path.name} line {line_no}: {len(cells)} columns, expected {len(header)}; skipped"
            )
            continue
        result.rows.append(Row(dict(zip(header, cells)), path.name, line_no))
    return result


def read_se16(path: Path) -> ReadResult:
    """Read an SE16 table dump (tab separated, 'Table:' title, then a header row)."""
    path = Path(path)
    result = ReadResult(kind=classify(path) or "unknown")
    header: list[str] | None = None
    for line_no, line in enumerate(read_text(path).splitlines(), start=1):
        if not line.strip() or line.lower().startswith(("table:", "number of entries")):
            continue
        cells = [c.strip() for c in line.split("\t")]
        if header is None:
            header = cells
            continue
        if len(cells) != len(header):
            result.issues.append(f"{path.name} line {line_no}: wrong column count, skipped")
            continue
        result.rows.append(Row(dict(zip(header, cells)), path.name, line_no))
    return result


def col(row: Row, *names: str):
    """Get a value by any of several header names (case and spacing ignored)."""
    wanted = {n.name_key(x) for x in names}
    for key, value in row.values.items():
        if isinstance(key, str) and n.name_key(key) in wanted:
            return value
    return None
