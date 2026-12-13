"""Match supplier names written by hand in the Excel files to SAP vendor numbers (LFA1).

The sheets write 'Taipei Thermal', 'Ho Chi' or 'TAIPEI THERMAL CONTROLS CO LTD' for the same
vendor. A name matches a vendor when its comparison key equals the vendor's key or is the
start of it. If that leaves more than one vendor, the vendors SAP lists for the item (price
conditions) decide. If nothing matches, the name stays unmatched and is flagged, not dropped.
"""
from __future__ import annotations

from ..clean import normalize as n


class SupplierMatcher:
    def __init__(self, vendors: dict[str, dict], item_vendors: dict[str, set[str]] | None = None):
        self.vendors = vendors
        self.keys = {code: n.name_key(v["name"]) for code, v in vendors.items()}
        self.item_vendors = item_vendors or {}

    def match(self, name: str, material: str | None = None) -> tuple[str | None, str]:
        """Return (vendor code or None, how it matched)."""
        key = n.name_key(name)
        if len(key) < 3:
            return None, "name too short to match"
        exact = [c for c, k in self.keys.items() if k == key]
        if len(exact) == 1:
            return exact[0], "exact"
        prefix = [c for c, k in self.keys.items() if k.startswith(key)]
        if len(prefix) == 1:
            return prefix[0], "short name"
        if len(prefix) > 1 and material in self.item_vendors:
            narrowed = [c for c in prefix if c in self.item_vendors[material]]
            if len(narrowed) == 1:
                return narrowed[0], "short name, narrowed by SAP item vendors"
        if prefix:
            return None, f"ambiguous: matches {len(prefix)} vendors"
        return None, "not a vendor in SAP (LFA1)"
