"""Cross-engine check of Shinhan purchase merchants after the table is parsed.

RapidOCR page and crop reads repeat the same Hangul errors, and the page read
often joins the card alias to the merchant. The lane crop is therefore kept
only when Windows OCR reads the same row identically, or when that exact name
was already confirmed this way elsewhere in the same statement. Without
Windows OCR the earlier two-read result is left unchanged.
"""
from __future__ import annotations
from pathlib import Path
from windows_ocr import compact, lane_text, read_windows, uncovered_ink

_RETRYABLE = {"전체 페이지 판독 누락", "재판독 불일치/저신뢰"}
_UNCONFIRMED = "Windows 글자 판독 미일치"


def collect(tab, page, y, lane, row, loc, cell, dy=.0065):
    """Keep the source strip of one ordinary purchase row, or None."""
    if tab.img is None or not page.get("image_path") or row.get("type") == "연회비":
        return None
    top, bottom = int((y - dy) * tab.h), int((y + dy) * tab.h)
    if not 0 <= top < bottom <= tab.h:
        return None
    return dict(row=row, loc=loc, crop=cell[2], score=cell[3], lane=lane,
                folder=str(Path(page["image_path"]).parent), strip=tab.img[top:bottom].copy())


def _read(items):
    import cv2
    strips = {}
    for i, item in enumerate(items):
        strips[f"{i:04}_1.png"] = item["strip"]
        strips[f"{i:04}_2.png"] = cv2.resize(item["strip"], None, fx=2, fy=2,
                                             interpolation=cv2.INTER_CUBIC)
    words = read_windows((items[0]["folder"], strips))
    for i, item in enumerate(items):
        names = [f"{i:04}_{k}.png" for k in (1, 2)]
        if any(name not in words for name in names):
            continue
        item["seen"], item["complete"] = set(), set()
        for name in names:
            width = strips[name].shape[1]
            left, right = item["lane"][0] * width, item["lane"][1] * width
            text = compact(lane_text(words[name], left, right))
            item["seen"].add(text)
            if not uncovered_ink(strips[name], left, right, words[name]):
                item["complete"].add(text)


def resolve(result, pages):
    """Apply the evidence to rows in place; pages is a list of item lists."""
    from card_table import error, issue_add
    items = []
    for page in pages:
        if page:
            try:
                _read(page)
            except Exception:
                continue  # Optional evidence unavailable for this page.
            items.extend(item for item in page if "seen" in item)
    known = {compact(item["crop"]) for item in items
             if item["score"] >= .73 and compact(item["crop"]) in item["complete"]} - {""}
    cleared = set()
    for item in items:
        row, text = item["row"], compact(item["crop"])
        issues = row["field_issues"].get("merchant", [])
        if issues:
            if not set(issues) <= _RETRYABLE or not text:
                continue
            if (item["score"] >= .73 and text in item["complete"]
                    or item["score"] >= .95 and text in known):
                row["merchant"] = item["crop"]
                del row["field_issues"]["merchant"]
                cleared.update(f"{item['loc']} 가맹점 {reason}" for reason in issues)
        else:
            value = compact(row.get("merchant"))
            if value and value not in item["seen"] and value not in known:
                issue_add(row["field_issues"], "merchant", _UNCONFIRMED)
                error(result, f"{item['loc']} 가맹점 {_UNCONFIRMED}")
    if cleared:
        result["errors"][:] = [e for e in result["errors"] if e not in cleared]
