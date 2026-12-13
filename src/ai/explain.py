"""Ask the AI to explain one product's change, check every reason, and fall back if needed.

Flow: comparison (code) -> payload (only needed fields) -> prompt (versioned file) -> model
-> verify (every cited id exists, quote is really in that remark, the remark counts as a
reason, the item really changed) -> answer. Any failure still returns the comparison and the
raw remarks, so procurement always gets something useful. Every call is logged.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from ..compare import ProductComparison
from .client import AIError
from .payload import build

PROMPT_VERSION = "explain_v2"
ROOT = Path(__file__).resolve().parent.parent.parent

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["total_direction", "summary", "themes", "items", "data_warnings"],
    "properties": {
        "total_direction": {"type": "string", "enum": ["up", "down", "same"]},
        "summary": {"type": "string"},
        "themes": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["theme", "explanation", "citations"],
            "properties": {
                "theme": {"type": "string"},
                "explanation": {"type": "string"},
                "citations": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["id", "quote"],
                    "properties": {"id": {"type": "string"}, "quote": {"type": "string"}}}},
            }}},
        "items": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["item", "status", "reasons", "comment"],
            "properties": {
                "item": {"type": "string", "description": "the item code only, e.g. 100018"},
                "status": {"type": "string",
                           "enum": ["explained", "partly explained", "unexplained", "no reason recorded"]},
                "reasons": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["id", "quote", "theme"],
                    "properties": {"id": {"type": "string"}, "quote": {"type": "string"},
                                   "theme": {"type": "string"}}}},
                "comment": {"type": "string"},
            }}},
        "data_warnings": {"type": "array", "items": {"type": "string"}},
    },
}


@dataclass
class CheckedReason:
    id: str
    quote: str
    theme: str
    ok: bool
    problem: str
    source: dict | None
    supplier: str | None


@dataclass
class Explanation:
    product: str
    used_ai: bool
    model: str | None
    prompt_version: str
    summary: str
    themes: list[dict] = field(default_factory=list)
    items: list[dict] = field(default_factory=list)      # per item: status, comment, CheckedReasons
    warnings: list[str] = field(default_factory=list)
    rejected: list[CheckedReason] = field(default_factory=list)
    error: str | None = None
    error_kind: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0


def load_prompt(version: str = PROMPT_VERSION) -> str:
    from ..config import resource_root

    return (resource_root() / "prompts" / f"{version}.md").read_text(encoding="utf-8")


def default_log_dir() -> Path:
    """logs/ next to the code when run from source; the user's data folder when installed."""
    import sys

    from ..config import settings_path

    return settings_path().parent / "logs" if getattr(sys, "frozen", False) else ROOT / "logs"


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def item_status(item, accepted_ids: set, ai_status: str) -> str:
    """The verdict comes from the checked citations, not from the model's own wording:
    every supplier whose price changed has a checked reason -> explained; some -> partly
    explained; none -> no reason recorded. Items where no supplier's own price changed
    (exchange rate only, new or dropped supplier) keep the model's verdict."""
    moved = [s for s in item.suppliers if s.status == "changed"]
    if not moved:
        return ai_status if ai_status in ("explained", "partly explained") and accepted_ids else (
            ai_status if ai_status not in ("explained", "partly explained") else "unexplained")
    covered = sum(1 for s in moved if any(e.id in accepted_ids for e in s.events))
    if covered == len(moved):
        return "explained"
    return "partly explained" if covered else "no reason recorded"


def verify(raw: dict, comparison: ProductComparison, index: dict) -> tuple[list[dict], list[CheckedReason], list[str]]:
    """Check the model's answer against the data. Returns (items, rejected reasons, problems)."""
    problems = []
    changed = {i.material: i for i in comparison.changed_items}
    expected_dir = "up" if comparison.delta > 0 else "down" if comparison.delta < 0 else "same"
    if raw.get("total_direction") != expected_dir:
        problems.append(f"the AI said the total went {raw.get('total_direction')}, but it went {expected_dir}")
    rejected: list[CheckedReason] = []
    items_out = []
    seen = set()
    for it in raw.get("items", []):
        text = str(it.get("item", "")).strip()
        m = re.match(r"\D*(\d{4,18})", text)  # accept '100018' or '100018 AIR FRYER BASKET'
        code = m.group(1).lstrip("0") if m else text
        if code not in changed:
            problems.append(f"the AI mentioned item {code!r}, which did not change; ignored")
            continue
        seen.add(code)
        checked = []
        for r in it.get("reasons", []):
            rid, quote = str(r.get("id", "")).strip(), str(r.get("quote", ""))
            ok, problem, source, supplier = True, "", None, None
            hit = index.get(rid)
            if hit is None:
                ok, problem = False, f"{rid} is not a remark in the data"
            else:
                item, s, e = hit
                source, supplier = e.source, s.supplier
                if item.material != code:
                    ok, problem = False, f"{rid} belongs to item {item.material}, not {code}"
                elif not quote or _norm(quote) not in _norm(e.remark):
                    ok, problem = False, f"the quote is not the remark's words (remark is {e.remark!r})"
                elif e.remark_status != "reason":
                    ok, problem = False, f"{rid} is '{e.remark_status}', which is not a reason"
            cr = CheckedReason(rid, quote, str(r.get("theme", "")), ok, problem, source, supplier)
            (checked if ok else rejected).append(cr)
        ai_status = it.get("status", "unexplained")
        status = item_status(changed[code], {r.id for r in checked}, ai_status)
        items_out.append({"item": code, "status": status, "ai_status": ai_status,
                          "comment": it.get("comment", ""), "reasons": checked})
    for code, item in changed.items():
        if code not in seen:  # the model skipped it: show it as unexplained rather than hide it
            items_out.append({"item": code, "status": item_status(item, set(), "unexplained"), "ai_status": None,
                              "comment": "Not covered by the AI answer.", "reasons": []})
    # Theme citations must also exist and quote the right words.
    for t in raw.get("themes", []):
        good = []
        for c in t.get("citations", []):
            hit = index.get(str(c.get("id", "")))
            if hit and _norm(c.get("quote", "")) in _norm(hit[2].remark) and hit[2].remark_status == "reason":
                good.append(c)
            else:
                rejected.append(CheckedReason(str(c.get("id")), str(c.get("quote")), t.get("theme", ""),
                                              False, "theme citation does not match the data", None, None))
        t["citations"] = good
    return items_out, rejected, problems


def fallback(comparison: ProductComparison, reason: str, kind: str | None = None) -> Explanation:
    """No AI: the comparison plus the raw remarks, each with its verdict and source."""
    items = []
    for i in comparison.changed_items:
        reasons = []
        for s in i.suppliers:
            for e in s.events:
                if e.remark_status == "reason":
                    caution = e.note if (e.contradicts or e.uncertain) else ""
                    reasons.append(CheckedReason(e.id, e.remark, "", True, caution, e.source, s.supplier))
        items.append({"item": i.material,
                      "status": "explained" if reasons else "no reason recorded",
                      "comment": "Raw supplier remarks (AI not used).", "reasons": reasons})
    return Explanation(comparison.product, False, None, PROMPT_VERSION,
                       summary="The AI explanation is not available. The comparison and the supplier remarks below "
                               "come straight from the files.",
                       items=items, error=reason, error_kind=kind)


def explain(comparison: ProductComparison, client, log_dir: Path | None = None,
            tag: str | None = None) -> Explanation:
    if not comparison.changed_items:
        return Explanation(comparison.product, False, None, PROMPT_VERSION,
                           summary="No item changed cost since last year.")
    payload, index = build(comparison)
    system = load_prompt()
    user = "<data>\n" + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n</data>"
    started = time.monotonic()
    record = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "product": comparison.product,
              "prompt_version": PROMPT_VERSION, "model": getattr(client, "model", None), "input": payload}
    if tag:
        record["tag"] = tag  # e.g. "evaluation", so the cost estimate can tell runs apart
    try:
        completion = client.complete(system, user, SCHEMA)
        raw = json.loads(completion.text)
    except AIError as exc:
        record.update(error=exc.kind, message=str(exc), seconds=round(time.monotonic() - started, 2))
        _log(record, log_dir)
        return fallback(comparison, str(exc), exc.kind)
    except ValueError:
        record.update(error="bad_json", seconds=round(time.monotonic() - started, 2))
        _log(record, log_dir)
        return fallback(comparison, "The AI answer was not valid JSON.", "bad_response")

    items, rejected, problems = verify(raw, comparison, index)
    warnings = list(raw.get("data_warnings", [])) + problems + payload["suspicious_text"]
    result = Explanation(
        comparison.product, True, completion.model, PROMPT_VERSION,
        summary=raw.get("summary", ""), themes=raw.get("themes", []), items=items, warnings=warnings,
        rejected=rejected, input_tokens=completion.input_tokens, output_tokens=completion.output_tokens,
        seconds=completion.seconds,
    )
    if any(p.startswith("the AI said the total went") for p in problems):
        # The summary contradicts the computed numbers: do not show it as the answer.
        result.summary = "The AI summary contradicted the computed numbers and was withheld. " \
                         "The checked reasons per item are shown below."
    record.update(output=raw, input_tokens=completion.input_tokens, output_tokens=completion.output_tokens,
                  seconds=completion.seconds,
                  verification={"accepted": sum(len(i["reasons"]) for i in items),
                                "rejected": [f"{r.id}: {r.problem}" for r in rejected], "problems": problems})
    _log(record, log_dir)
    return result


def _log(record: dict, log_dir: Path | None) -> None:
    folder = Path(log_dir) if log_dir else default_log_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / "ai_runs.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
    except OSError:
        pass  # logging must never break the answer
