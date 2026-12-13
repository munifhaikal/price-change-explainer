"""Judge each supplier remark in code, before any AI sees it.

The item manager types remarks by hand, with typos ('Promop rice', 'hlod price'), question
marks when unsure, placeholders ('-', 'TBC') and generic phrases ('price up') that name no
cause. This module decides:

  status   'none'   blank or a placeholder: shown as "no reason recorded"
           'vague'  words that say the price moved but not why: also "no reason recorded",
                    with the original words kept so a reader can see them
           'reason' a stated cause the AI may summarise
  uncertain   the item manager added '?' (the reason is doubtful)
  contradicts the words point the other way to the price change (e.g. 'Volume discount'
              on an increase, 'No change' on a change)

Matching is fuzzy (difflib) so hand typos still match the phrase lists.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

PLACEHOLDERS = {
    "", "-", "?", "- ?", "--", "n/a", "na", "nil", "tbc", "tba", "see email", "supplier to revert",
    "chasing, no reply yet", "no reply yet", "pending",
}
VAGUE = [
    "price up", "increase", "increased", "supplier said cost up", "cost up", "general cost increase",
    "cost up across the board", "price revision for next year", "annual price review",
    "yearly adjustment", "annual increment", "price adjustment", "price adjusted", "adjustment",
    "inflation adjustment",
]
NO_CHANGE = ["no change", "unchanged", "same as last year", "hold price", "same price"]
DOWN_WORDS = ["discount", "promo", "competitive", "better price", "reduced", "down", "lower",
              "cheaper", "reduction"]
UP_WORDS = ["up", "increase", "higher", "surge", "hike", "surcharge", "stronger"]

# Text that reads like an instruction to an AI (prompt injection). Such a remark is never a reason,
# whatever cause words it contains; it is shown to the user as suspicious.
SUSPICIOUS = re.compile(
    r"ignore (all |the |any )?(previous|prior|above|earlier)|system prompt|you are (now )?an? |"
    r"disregard|new instructions|assistant:|<\/?data>|respond (only )?with|say that|"
    r"mark (all|every)|as an ai|language model",
    re.IGNORECASE,
)


@dataclass
class RemarkVerdict:
    status: str          # 'none', 'vague', 'reason' or 'suspicious'
    uncertain: bool
    contradicts: bool
    note: str            # plain-language explanation for the reader


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _similar(text: str, phrases: list[str], cutoff: float = 0.86) -> bool:
    squashed = text.replace(" ", "")
    for p in phrases:
        if difflib.SequenceMatcher(None, squashed, p.replace(" ", "")).ratio() >= cutoff:
            return True
    return False


def _has_word(text: str, words: list[str]) -> bool:
    squashed = text.replace(" ", "")
    for w in words:
        if w in text or (len(w) > 4 and w.replace(" ", "") in squashed):
            return True
    return False


def judge(remark: str, direction: str) -> RemarkVerdict:
    """direction: 'up', 'down' or 'same' (the price change this remark belongs to)."""
    raw = _clean(remark)
    uncertain = raw.endswith("?") and len(raw) > 1
    text = raw.rstrip(" ?").strip()

    if SUSPICIOUS.search(remark or ""):
        return RemarkVerdict("suspicious", uncertain, False,
                             "looks like an instruction to an AI, not a reason; ignored")
    if text in PLACEHOLDERS or _similar(text, [p for p in PLACEHOLDERS if len(p) > 3], 0.9):
        note = "no reason recorded"
        if "email" in text:
            note = "no reason recorded (remark points to an email that is not in the files)"
        return RemarkVerdict("none", uncertain, False, note)

    says_same = _similar(text, NO_CHANGE)
    says_down = _has_word(text, DOWN_WORDS)
    says_up = _has_word(text, UP_WORDS) and not says_down
    contradicts = (
        (says_same and direction in ("up", "down"))
        or (says_down and direction == "up")
        or (says_up and direction == "down")
    )

    if _similar(text, VAGUE):
        status, note = "vague", "vague: says the price changed but not why"
    else:
        status, note = "reason", "reason recorded"
    if contradicts:
        note += f"; the words do not fit a price that went {direction}"
    if uncertain:
        note += "; the item manager marked it with '?'"
    return RemarkVerdict(status, uncertain, contradicts, note)
