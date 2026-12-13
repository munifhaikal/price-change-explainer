"""Cut a small sample data set out of the full exports, by script (never by hand).

    python sample_data/make_sample.py --exports <full exports> --company <full company files>
                                      [--products 200001 200004 200006] [--exclude 200010 200011 200012]

What it does
  * keeps the same folder layout: sample_data/exports and sample_data/company_files/<same subfolders>
  * SAP report files: copies every line that is not a data row (titles, page headers, column
    headers) and only the data rows of the chosen products, their components and their
    suppliers, so the sample keeps all the quirks of the real export
  * SE16 tables: same idea; "Number of entries selected" and "Total lines" are recounted
  * Excel files: copies the Old Product Bom sheet of each chosen product and the price list
    of each of its components, unchanged
  * refuses products from the evaluation set (--exclude), so the tests stay on unseen data
The full files are only read. Nothing outside sample_data/ is written.
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import config  # noqa: E402
from src.clean.normalize import material_code, vendor_code  # noqa: E402
from src.ingest import sap  # noqa: E402
from src.safe_files import read_text  # noqa: E402
from src.link import load  # noqa: E402

OUT = ROOT / "sample_data"
DEFAULT_PRODUCTS = ["200001", "200004", "200006"]
DEFAULT_EXCLUDE = ["200010", "200011", "200012"]   # kept unseen for the evaluation


def _fields(line: str, sep: str) -> list[str]:
    return [f.strip() for f in line.rstrip("\r\n").split(sep)]


def _is_code(text: str, digits: int) -> bool:
    return bool(re.fullmatch(rf"0*\d{{1,{digits}}}", text)) and len(text) >= 6


def filter_report(src: Path, dst: Path, keep_row) -> int:
    """Copy a ';' report, dropping data rows that keep_row() rejects. Returns rows kept."""
    text = read_text(src)
    out, kept = [], 0
    for line in text.splitlines(keepends=True):
        f = _fields(line, ";")
        if f and _is_code(f[0], 18) or (f and f[0] == "*" and re.search(r"\d{6,18}", line)):
            if not keep_row(f, line):
                continue
            if f[0] != "*":
                kept += 1
        out.append(line)
    final = []
    for line in out:
        if line.startswith("**") and "Total lines" in line:
            line = re.sub(r"(Total lines;)\d+", rf"\g<1>{kept}", line)
        final.append(line)
    dst.write_text("".join(final), encoding="utf-8")
    return kept


def filter_se16(src: Path, dst: Path, keep_row) -> int:
    text = read_text(src)
    lines = text.splitlines(keepends=True)
    header_seen, out, kept = False, [], 0
    for line in lines:
        f = _fields(line, "\t")
        if not header_seen:
            out.append(line)
            header_seen = len(f) > 2 and f[0].isupper() and f[0].isalpha()
            continue
        if line.strip() and not keep_row(f):
            continue
        kept += bool(line.strip())
        out.append(line)
    final = [re.sub(r"(Number of entries selected:\s*)\d+", rf"\g<1>{kept}", l) for l in out]
    dst.write_text("".join(final), encoding="utf-8")
    return kept


def main() -> int:
    s = config.load()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--exports", default=s.exports_dir)
    ap.add_argument("--company", default=s.company_dir)
    ap.add_argument("--products", nargs="+", default=DEFAULT_PRODUCTS)
    ap.add_argument("--exclude", nargs="+", default=DEFAULT_EXCLUDE)
    a = ap.parse_args()

    products = [material_code(p) for p in a.products]
    banned = {material_code(p) for p in a.exclude} & set(products)
    if banned:
        raise SystemExit(f"Refusing: {', '.join(sorted(banned))} are evaluation products and must stay unseen.")
    if len(products) > 3:
        raise SystemExit("The sample holds at most 3 products.")
    exports, company = Path(a.exports), Path(a.company)
    if OUT.resolve() in (exports.resolve(), company.resolve()):
        raise SystemExit("Point --exports/--company at the full data, not at the sample.")

    ds = load(exports, company)
    missing = [p for p in products if p not in ds.sap.costed]
    if missing:
        raise SystemExit(f"Not in the costed BOM: {', '.join(missing)}")

    components = {l["material"] for p in products for l in ds.sap.bom.get(p, []) + ds.sap.costed.get(p, [])}
    materials = set(products) | components
    vendors = {pc["vendor"] for pc in ds.sap.price_conditions if pc["material"] in components}

    out_exp, out_com = OUT / "exports", OUT / "company_files"
    for d in (out_exp, out_com):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)

    found = sap.find_exports(exports)
    report = {}
    for kind, path in found.items():
        dst = out_exp / path.name
        if kind in ("bom", "costed_bom"):
            report[path.name] = filter_report(path, dst, lambda f, line: any(p in line for p in products))
        elif kind == "price_conditions":
            report[path.name] = filter_report(path, dst, lambda f, line: material_code(f[2]) in components)
        elif kind == "se16:MARA":
            report[path.name] = filter_se16(path, dst, lambda f: material_code(f[0]) in materials)
        elif kind == "se16:LFA1":
            report[path.name] = filter_se16(path, dst, lambda f: vendor_code(f[0]) in vendors)
        else:  # exchange rates and anything else: copy whole
            shutil.copyfile(path, dst)
            report[path.name] = "copied"

    wanted = {ob.source_file for p, ob in ds.old_boms.items() if p in products}
    wanted |= {pl.source_file for m, pl in ds.price_lists.items() if m in components}
    for path in sorted(company.rglob("*.xlsx")):
        if path.name in wanted:
            dst = out_com / path.relative_to(company)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dst)
            report[str(path.relative_to(company))] = "copied"

    for name, what in report.items():
        print(f"  {name}: {what if isinstance(what, str) else f'{what} rows kept'}")
    print(f"Sample written to {OUT} for products {', '.join(products)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
