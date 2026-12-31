"""NH current-billing table vs separately printed installment-price schedule.

This is a structural separator, not transaction-value deduplication. A
schedule is recognized from the heading and distinct ordered column roles.
An incomplete heading is a review boundary, never proof that a page is empty.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import re
import unicodedata

_LIMIT = .947
_HEADER_ROLES = {
    "이용일": "date", "이용일자": "date",
    "이용카드": "card",
    "이용가맹점": "merchant", "이용가맹점명": "merchant",
    "개월": "months", "할부개월": "months",
    "원금": "principal", "수수료": "fee",
    "할부가격": "price",
}
_ORDER = ("date", "card", "merchant", "months", "principal", "fee", "price")
_DISTINCT = {"card", "merchant", "months", "price"}
_MAIN_EXCLUSIVE = {"가맹점명", "이용금액", "구분", "결제후잔액"}
_TITLE = re.compile(
    r"^할부가격(?:\(할부원금\+?전체할부기간동안의할부수수료총액\))?"
    r"상세(?:내역)?[:：]?(?:승인시점기준금액이며.*)?$"
)
_DATE = re.compile(r"^\d{1,4}[./-]\d{1,2}(?:[./-]\d{1,2})?(?:\s|$)")
_MONEY = re.compile(r"^[+−–-]?\d[\d,]*(?:원)?$")


def compact(s):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(s)))


def reliable(t):
    q = t.get("score", 0)
    return isinstance(q, (int, float)) and math.isfinite(q) and .80 <= q <= 1


@dataclass(frozen=True)
class AppendixScope:
    start: float = _LIMIT
    present: bool = False
    confirmed: bool = False
    resumed_primary: bool = False

    def contains(self, t):
        # Footer/other content after an identified appendix is not part of
        # the current billing table. Unrelated ordinary pages retain behavior.
        return not self.present or t["y"] < self.start


def _header_candidates(lines):
    result = []
    for line in lines:
        picked = {}
        duplicates = set()
        for t in line:
            role = _HEADER_ROLES.get(compact(t["s"]))
            if not role or not reliable(t):
                continue
            if role in picked:
                duplicates.add(role)
            picked[role] = t
        if duplicates:
            continue
        roles = set(picked)
        # The shared '원금/수수료' labels do not distinguish the tables.
        # Require the schedule's unique price column and at least two
        # additional special roles, an independently ordered header, and
        # one ordinary money role. Header alone needs all seven roles.
        if not ("price" in roles and len(roles & _DISTINCT) >= 3
                and bool(roles & {"principal", "fee"})):
            continue
        ordered = [picked[role] for role in _ORDER if role in picked]
        if any(b["x"] - a["x"] < .012 for a, b in zip(ordered, ordered[1:])):
            continue
        start = min(t["top"] for t in ordered)
        midpoint = sum(t["y"] for t in ordered) / len(ordered)
        result.append((start, midpoint, roles == set(_ORDER)))
    return result


def detect_appendix(lines):
    """Return a boundary independently of a monetary total or row value.

    A complete 7-role header also identifies the appendix when its title
    was unread. A title/partial header without independent corroboration
    still prevents later uncertain rows from being treated as transactions,
    but the caller must report review. A merchant containing the title
    text is not a standalone heading.
    """
    titles = []
    for line in lines:
        if not line:
            continue
        text = "".join(compact(t["s"]) for t in line)
        if _TITLE.fullmatch(text):
            titles.append((min(t["top"] for t in line), all(reliable(t) for t in line)))
    headers = _header_candidates(lines)
    claims = []
    for start, strong in titles:
        following = [(h, full) for h, y, full in headers if 0 <= y - start <= .11]
        claims.append((start, bool(following) and (strong or any(full for _, full in following))))
    for start, y, full in headers:
        matching = [(t, strong) for t, strong in titles if 0 <= y - t <= .11]
        if not matching:
            claims.append((start, full))
    if not claims:
        return AppendixScope()
    start, confirmed = min(claims)
    # If a second *current billing* header resumes after the appendix,
    # the geometry is ambiguous. Do not silently claim full document scope.
    resumed = any(
        min(t["y"] for t in line) > start
        and len({compact(t["s"]) for t in line} & _MAIN_EXCLUSIVE) >= 3
        for line in lines if line
    )
    return AppendixScope(max(0, min(start, _LIMIT)), True, confirmed and not resumed, resumed)


def safe_appendix_only(scope, prefix_lines, bounds):
    """A whole-page exclusion needs a confirmed top-of-page schedule.

    A late schedule heading following unidentified pixels/transaction-like
    OCR cannot prove that the preceding part of a page had no transactions.
    """
    if not (scope.present and scope.confirmed and scope.start <= .20 and bounds is None):
        return False
    for line in prefix_lines:
        if any(compact(t["s"]) in _MAIN_EXCLUSIVE for t in line):
            return False
        if (any(t["x"] < .30 and _DATE.match(t["s"]) for t in line)
                and any(t["x"] > .30 and _MONEY.fullmatch(compact(t["s"])) for t in line)):
            return False
    return True
