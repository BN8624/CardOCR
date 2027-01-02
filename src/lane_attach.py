"""Merge second-chance table rows into an issuer parser's result.

The issuer parser stays the base. A flagged cell is filled only by a value two
OCR engines agree on, a contradiction flags both readings, and rows the parser
missed are added. Without Windows OCR and a page image nothing changes.
"""
from __future__ import annotations
import contextvars
import re
from calendar import monthrange
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from difflib import SequenceMatcher

import lane_reader as lanes
import name_evidence
from card_table import amount, cluster, tight
from windows_ocr import compact

NUMERIC = ("original_amount", "billed_principal", "fee", "remaining", "benefit_amount", "points")
LABEL = dict(date="이용일", merchant="가맹점", card="카드", original_amount="이용금액", billed_principal="원금",
             fee="수수료", remaining="잔액", benefit_amount="혜택금액", benefit_type="혜택구분", points="포인트",
             installment="할부", approval_no="승인번호")
DOUBT = "두 글자 판독기가 일치하지 않아 원본 확인 필요"
LOST = "잘리거나 읽지 못한 거래 줄이라 원본 확인 필요"
COPY = "중복 목록"
CONFLICT = "기존 판독과 재판독 값이 서로 달라 원본 확인 필요"
ALIGN = {"SAMSUNG", "NH", "HYUNDAI", "SHINHAN"}
# These parsers already demand two engines or a row proof of their own.
TRUSTED = {"SHINHAN"}
_CARD_TOTAL = re.compile(r"(\d{1,4})건[/／]?(-?[\d,.]+)원?")


def corporate(doc):
    return any("신한카드법인" in tight(t.get("text", "")) for p in doc["pages"] for t in p.get("tokens", []))


def _month(y, m, step):
    k = y * 12 + m - 1 + step
    return k // 12, k % 12 + 1


def window_of(tokens, issuer):
    """Purchase window printed on this page, or bounded by its closing date."""
    found = lanes.period(tokens)
    if found or issuer != "HYUNDAI":
        return found
    text = "|".join(tight("".join(t["t"] for t in lanes._line(tokens, y)))
                    for y in cluster([t["y"] for t in tokens if t["y"] < .45], .004))
    pay = re.search(r"결제일[:：]?(20\d\d)년(\d{1,2})월(\d{1,2})일", text)
    made = re.search(r"작성기준일[:：]?(\d{1,2})월(\d{1,2})일", text)
    try:
        if pay and made:
            paid = date(int(pay[1]), int(pay[2]), int(pay[3]))
            close = date(paid.year, int(made[1]), int(made[2]))
            if close > paid:
                close = close.replace(year=paid.year - 1)
            return (close - timedelta(days=35), close) if (paid - close).days <= 45 else None
        title = re.search(r"(20\d\d)년(\d{1,2})월현대카드이용대금명세서", text)
        if title:
            y, m = int(title[1]), int(title[2])
            a = _month(y, m, -2)
            return date(*a, 1), date(y, m, monthrange(y, m)[1])
    except ValueError:
        pass
    return None


def ink_rows(page, region, rows):
    """Printed marks in the date lane, counted without any OCR text."""
    import cv2
    import numpy as np
    dated = [r for r in rows if r["dated"]]
    lo, hi = dated[0]["lanes"]["date"][:2]
    h, w = page.image.shape
    top, bottom = int(dated[0]["top"] * h), int(dated[-1]["bottom"] * h)
    ink = (page.image[top:bottom, int(lo * w):int(hi * w)] < 150).astype("uint8")
    if not ink.size:
        return []
    rule = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, max(12, int(ink.shape[1] * .6))), np.uint8))
    ink = cv2.subtract(ink, cv2.dilate(rule, np.ones((3, 1), np.uint8)))
    dark = (ink.sum(1) >= 4).astype(int)
    spans = np.flatnonzero(np.diff(np.r_[0, dark, 0])).reshape(-1, 2)
    # Every band must be as tall as a digit and hold one dated row only.
    marks = [(top + (a + b) / 2) / h for a, b in spans if b - a >= h * .0035]
    return marks


def _bands(page, lane, top, bottom):
    """(centre, width) of every inked strip of one lane, frame lines removed."""
    import cv2
    import numpy as np
    h, w = page.image.shape
    a, lo, hi = int(top * h), int(lane[0] * w), int(lane[1] * w)
    ink = (page.image[a:int(bottom * h), lo:hi] < 150).astype("uint8")
    if not ink.size:
        return []
    for kernel, grow in (((1, max(12, int(ink.shape[1] * .6))), (3, 1)), ((max(12, int(h * .012)), 1), (1, 3))):
        line = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones(kernel, np.uint8))
        ink = cv2.subtract(ink, cv2.dilate(line, np.ones(grow, np.uint8)))
    dark = (ink.sum(1) >= 4).astype(int)
    out = []
    for x, y in np.flatnonzero(np.diff(np.r_[0, dark, 0])).reshape(-1, 2):
        across = np.flatnonzero(ink[x:y].any(0))
        if y - x >= h * .0008:
            out.append(((a + (x + y) / 2) / h, int(across[-1] - across[0])))
    return out


def lost_rows(page, rows):
    """[(row above, y)] of printed purchases no engine could read.

    A scanner can swallow most of a line's height. Its remains still ink the
    date and the amount lanes at one height inside a gap one row wide.
    """
    from statistics import median
    dated = [r for r in rows if r["dated"]]
    if len(dated) < 4 or "billed_principal" not in dated[0]["lanes"]:
        return []
    pitch = median(b["y"] - a["y"] for a, b in zip(rows, rows[1:]))
    out, wide = [], None
    for a, b in zip(rows, rows[1:]):
        if a.get("summary") or b.get("summary") or not pitch * 1.5 < b["y"] - a["y"] < pitch * 2.4:
            continue
        lanes_ = a["lanes"]
        if wide is None:
            wide = median([w for r in dated for y, w in _bands(page, lanes_["date"], r["y"] - pitch / 2, r["y"] + pitch / 2)
                           if abs(y - r["y"]) < pitch * .2] or [0])
        inside = (a["y"] + pitch * .6, b["y"] - pitch * .6)
        paid = [y for y, _ in _bands(page, lanes_["billed_principal"], *inside)]
        found = [y for y, w in _bands(page, lanes_["date"], *inside)
                 if wide and wide * .7 < w < wide * 1.3 and any(abs(y - v) < .002 for v in paid)]
        if len(found) == 1:
            out.append((a, found[0]))
    return out


def _lost_row(number, y, above):
    """A placeholder keeping the place of an unread purchase in the output."""
    row = dict(page=number, date=None, merchant=None, original_amount=None, billed_principal=None, fee=None,
               billed_amount=None, remaining=None, benefit_amount=None, benefit_type=None, points=None,
               installment=None, installment_months=None, installment_round=None, card=None, cancel=False,
               type="이용", source=f"{number}쪽 y={y:.5f}", field_issues={}, confirmed_blank_fields=[], note=LOST)
    for k in ("statement_scope", "statement_month", "statement_month_basis", "usage_period_end_month",
              "printed_statement_month", "payment_month"):
        if above.get(k) is not None:
            row[k] = above[k]
    for k in ("date", "merchant", "original_amount", "billed_principal", "fee", "billed_amount", "cancel",
              "installment_months"):
        row["field_issues"][k] = [LOST]
    return row


def _holds(row, y):
    step = row.get("step")
    return abs(y - row["y"]) < step * .5 if step else row["top"] <= y < row["bottom"]


def proven(page, region, rows):
    dated = [r for r in rows if r["dated"]]
    if len(dated) != len([r for r in rows if not r.get("summary")]):
        return False
    marks = ink_rows(page, region, rows)
    if "step" in dated[0]:
        # Stacked layouts print the card number in part of the date lane's rows.
        marks = [y for y in marks if any(_holds(r, y) for r in dated)]
    marks = [y for y in marks if not any(r.get("summary") and _holds(r, y) for r in rows)]
    return len(marks) == len(dated) and all(sum(_holds(r, y) for y in marks) == 1 for r in dated)


def _confusable(rows):
    """One differing syllable from a far commoner name is a glyph error risk."""
    names = {}
    for r in rows:
        c = r["cells"].get("merchant")
        if c and c["ok"]:
            names.setdefault(c["value"], []).append(c)
    for name, cells in names.items():
        for other, more in names.items():
            if other != name and len(other) == len(name) and len(more) > len(cells) \
                    and sum(a != b for a, b in zip(name, other)) == 1 \
                    and all("가" <= a <= "힣" and "가" <= b <= "힣" for a, b in zip(name, other) if a != b):
                for c in cells:
                    c["ok"] = False


def _names(pages):
    """Re-judge every merchant from several renderings of its own image."""
    cells, images = [], []
    for page, found in pages.values():
        for v in found:
            for r in v["rows"]:
                c = r["cells"].get("merchant")
                if r.get("summary") or c is None or c["blank"]:
                    continue
                c.update(worn=v["fit"][1] == "fax",
                         windows=c.get("views", []) + page.windows(r, "merchant"))
                cells.append(c)
                images.append(page.crops(r, "merchant"))
    try:
        evidence = name_evidence.read_names(images, [c["windows"] for c in cells])
    except Exception:
        # Without this evidence two equal misreads cannot be told from a name.
        evidence = [None] * len(cells)
    for c, e in zip(cells, evidence):
        c["names"] = e
    name_evidence.judge(cells)


def _misplaced(rows):
    """Distrust a date whose one-digit variant would restore printed order.

    Both engines read a worn 6 as 8 (or 0, 3, 5, 9), so agreement is not proof.
    """
    plain = [r for r in rows if _installment(r["cells"])[0] == "none" and r["cells"]["date"]["value"]]
    days = [r["cells"]["date"]["value"][-4:] for r in plain]
    out = []
    for i, r in enumerate(plain):
        before = [d for d in days[max(0, i - 2):i]]
        after = [d for d in days[i + 1:i + 3]]
        if not before or not after or not before[-1] <= after[0] or before[-1] <= days[i] <= after[0]:
            continue
        for k, ch in enumerate(days[i]):
            if ch in "035689" and any(before[-1] <= days[i][:k] + o + days[i][k + 1:] <= after[0] for o in "035689" if o != ch):
                out.append(r)
                break
    for r in out:
        r["cells"]["date"]["ok"] = False


def _wear(items, proven_sum):
    """A faxed 6/8 or worn syllable fools both engines alike; only sums help."""
    rows = [r for r in items if r.get("worn")]
    swap = str.maketrans("68", "86")
    for i, r in enumerate(rows):
        cells = r["cells"]
        if not proven_sum:
            for field in ("original_amount", "billed_principal"):
                if re.search(r"[68]", str(cells[field]["value"])):
                    cells[field]["ok"] = False
        day = cells["date"]["value"]
        if day and re.search(r"[68]", day):
            near = [rows[k]["cells"]["date"]["value"] for k in (i - 1, i + 1) if 0 <= k < len(rows)]
            other = [day[:k] + day[k].translate(swap) + day[k + 1:] for k in range(len(day)) if day[k] in "68"]
            if len(near) == 1 and None not in near and len(day) == 4 and r.get("window"):
                # The first or last line has one neighbour; the period bounds the other side.
                def fits(v):
                    at = lanes.digits(v) and lanes.dated(v, r["window"])
                    return bool(at) and r["window"][0] <= at <= r["window"][1]
                if fits(day) and not any(fits(o) for o in other):
                    continue
            if len(near) < 2 or None in near or any(lanes.digits(o) and near[0] <= o <= near[1] for o in other):
                cells["date"]["ok"] = False


def _installment(cells):
    """(state, months, round): state is 'none', 'ok' or 'doubt'."""
    if "installment_months" in cells:
        a, b = cells["installment_months"], cells["installment_round"]
        if all(c["blank"] or (c["ok"] and c["value"] == 0) for c in (a, b)):
            return "none", None, None
        if a["ok"] and b["ok"] and 1 <= b["value"] <= a["value"]:
            return "ok", a["value"], b["value"]
        return "doubt", None, None
    c = cells.get("installment")
    if c is None or c["blank"] or (c["ok"] and c["value"] == "0/0"):
        return "none", None, None
    if c["ok"]:
        a, b = map(int, c["value"].split("/"))
        return "ok", a, b
    return "doubt", None, None


def to_row(item, number, issuer, key, window, scope):
    """One result row; unconfirmed cells stay as flagged candidates."""
    cells = item["cells"]
    row = dict(page=number, date=None, merchant=None, original_amount=None, billed_principal=None, fee=None,
               billed_amount=None, remaining=None, benefit_amount=None, benefit_type=None, points=None,
               installment=None, installment_months=None, installment_round=None, card=None, cancel=False,
               type="이용", source=f"{number}쪽 y={item['y']:.5f}", statement_scope=scope,
               field_issues={}, confirmed_blank_fields=[], note=None)
    issues, blank = row["field_issues"], row["confirmed_blank_fields"]

    def doubt(field, why=DOUBT):
        issues.setdefault(field, []).append(why)
    state, months, round_ = _installment(cells)
    if state == "doubt":
        doubt("installment")
    else:
        row.update(installment_months=months, installment_round=round_)
        if state == "none":
            blank += ["installment", "installment_months", "installment_round"]
        row["type"] = "할부" if state == "ok" else "일시불"
    for field in ("merchant", "card", "benefit_type", "approval_no") + NUMERIC:
        c = cells.get("gross" if key == "SHINHAN_CORPORATE" and field == "original_amount" else field)
        if c is None:
            continue
        if c["blank"]:
            blank.append(field)
            continue
        masked = field == "card" and "*" in str(c["value"])
        row[field] = c["text"].strip() if field in ("merchant", "card", "benefit_type") and c["text"] and not masked else c["value"]
        if not c["ok"]:
            doubt(field)
    c = cells["date"]
    full = lanes.dated(c["value"], window, round_) if c["ok"] and state != "doubt" else None
    if full:
        row.update(date=full.isoformat(), date_source="printed", date_role="usage")
    elif c["value"]:
        v = c["value"][-4:]
        row["date"] = f"{v[:2]}-{v[2:]}"
        doubt("date", "이용일 연도 미확정" if c["ok"] else DOUBT)
        if c["ok"] and issuer == "HYUNDAI":
            row["printed_month_day"] = f"{v[:2]}/{v[2:]}"
        own = _user_date(cells, item["attested"]) if item.get("attested") else None
        if own:
            row.pop("printed_month_day", None)
            issues.pop("date")
            row.update(date=own, source_date=f"{v[:2]}-{v[2:]}", date_source="user", date_role="usage",
                       segment_start_page=item["attested"]["start_page"])
        elif item.get("by_scan") and not full:
            row.pop("printed_month_day", None)
            issues.pop("date")
            row.update(date=item["by_scan"], source_date=f"{v[:2]}-{v[2:]}", date_source="scan", date_role="usage")
    if window and issuer in ("SAMSUNG", "SHINHAN"):
        end = window[1].isoformat()[:7]
        row.update(statement_month=end, statement_month_basis="usage_period_end", usage_period_end_month=end)
    settle(row, issuer)
    return row


def settle(row, issuer):
    """Derive only the payable amount and the cancellation sign."""
    issues, blank = row["field_issues"], row["confirmed_blank_fields"]
    if row.get("original_amount") is not None and "original_amount" not in issues and "billed_principal" not in issues:
        row["cancel"] = row["original_amount"] < 0 or (row.get("billed_principal") or 0) < 0
        issues.pop("cancel", None)
    principal, fee = row.get("billed_principal"), row.get("fee")
    sure = principal is not None and "billed_principal" not in issues and "fee" not in issues
    if sure and fee is None and "fee" in blank and issuer in ("SAMSUNG", "SHINHAN"):
        fee = 0
    if sure and fee is not None:
        row["billed_amount"] = principal + fee
        issues.pop("billed_amount", None)


def audit(rows):
    """Flag amounts that printed installment arithmetic or a stray mark refutes."""
    for r in rows:
        issues = r.setdefault("field_issues", {})
        n, k = r.get("installment_months"), r.get("installment_round")
        total, paid = r.get("original_amount"), r.get("billed_principal")
        if type(n) is int and type(k) is int and 1 <= k <= n and n > 1 and total and paid and total > 0 and paid > 0 \
                and not any(issues.get(f) for f in ("installment", "original_amount", "billed_principal")):
            # Equal shares in won or hundreds; the first month takes the rest.
            parts = [total // n // unit * unit for unit in (1, 10, 100)]
            if paid not in [total - v * (n - 1) if k == 1 else v for v in parts]:
                for f in ("original_amount", "billed_principal"):
                    issues.setdefault(f, []).append("할부 계산이 맞지 않아 원본 확인 필요")
        elif not n and not r.get("installment") and abs(r.get("fee") or 0) in range(1, 10) and not issues.get("fee"):
            issues.setdefault("fee", []).append("일시불 수수료로 보기 어려운 값이라 원본 확인 필요")


def _like(old, new):
    """Agreement score of a parser row and a second-chance row."""
    score = 0
    for field, w in (("billed_principal", 3), ("original_amount", 3)):
        a, c = old.get(field), new["cells"].get(field)
        if a is not None and c and c["value"] is not None:
            score += w if a == c["value"] else -1
    a, b = re.sub(r"\D", "", str(old.get("date") or old.get("source_date") or ""))[-4:], (new["cells"]["date"]["value"] or "")[-4:]
    if a and b:
        score += 2 if a == b else -1
    a, b = compact(old.get("merchant") or ""), new["cells"]["merchant"]["value"]
    if a and b:
        score += 2 if a == b else len(set(a) & set(b)) / max(len(set(a)), len(set(b)))
    return score


def align(old, new):
    """Order-preserving pairs [(old|None, new|None)] of two row lists."""
    n, m = len(old), len(new)
    best = [[0.] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            s = _like(old[i], new[j])
            best[i][j] = max(best[i + 1][j], best[i][j + 1], best[i + 1][j + 1] + s if s >= 2 else 0.)
    out, i, j = [], 0, 0
    while i < n and j < m:
        s = _like(old[i], new[j])
        if s >= 2 and best[i][j] == best[i + 1][j + 1] + s:
            out.append((old[i], new[j]))
            i, j = i + 1, j + 1
        elif best[i][j] == best[i + 1][j]:
            out.append((old[i], None))
            i += 1
        else:
            out.append((None, new[j]))
            j += 1
    return out + [(r, None) for r in old[i:]] + [(None, r) for r in new[j:]]


def _refuted(value, cell, trusted):
    """The repeated image reading contradicts a name the parser kept."""
    e, value = cell.get("names"), name_evidence.tidy(value or "")
    if not e or not value or value.isascii():
        return False
    if e.text == value:
        return cell.get("twin", False)
    return not trusted or e.count >= 4 and name_evidence.twins(e.text, value)


def overlay(row, item, fresh, issuer):
    """Fill, confirm or contradict one parser row with the second reading."""
    issues, blank = row.setdefault("field_issues", {}), row.setdefault("confirmed_blank_fields", [])
    cells, touched = item["cells"], False

    def put(field, value):
        row[field] = value
        issues.pop(field, None)
        if field in blank:
            blank.remove(field)
    for field in ("date", "merchant") + NUMERIC:
        c = cells.get(field)
        if c is None:
            continue
        sure = field not in fresh["field_issues"] and fresh.get(field) is not None
        bad = bool(issues.get(field)) or (row.get(field) is None and field not in blank)
        if field == "date":
            if sure and (bad or len(str(row.get("date") or "")) < 10):
                put("date", fresh["date"])
                for k in ("source_date", "printed_month_day"):
                    row.pop(k, None)
                for k in ("date_source", "date_role", "source_date", "segment_start_page"):
                    if k in fresh:
                        row[k] = fresh[k]
                touched = True
            elif sure and row["date"] != fresh["date"] and not row.get("installment_round"):
                issues.setdefault(field, []).append(CONFLICT)
            elif bad and fresh.get("printed_month_day") and not row.get("printed_month_day"):
                row.update(date=fresh["date"], printed_month_day=fresh["printed_month_day"], date_source=None)
                issues[field] = fresh["field_issues"]["date"]
            continue
        same = compact(row.get(field) or "") == c["value"] if field == "merchant" else row.get(field) == c["value"]
        if bad and sure:
            put(field, fresh[field])
            touched = True
        elif bad and c["blank"] and row.get(field) is None and field not in ("merchant", "original_amount"):
            issues.pop(field, None)
            blank.append(field)
            touched = True
        elif not bad and sure and not same:
            issues.setdefault(field, []).append(CONFLICT)
        elif issuer not in TRUSTED and not bad and field == "merchant" and not sure and compact(row.get(field) or "") not in c["seen"]:
            issues.setdefault(field, []).append(DOUBT)
        elif not bad and field == "merchant" and not sure and _refuted(row.get(field), c, issuer in TRUSTED):
            issues.setdefault(field, []).append(DOUBT)
        elif issuer in TRUSTED and not bad:
            continue
        elif not bad and row.get(field) is not None and field != "merchant" and c["blank"]:
            # A number with no ink in its printed cell is a stray mark.
            row[field] = None
            issues.pop(field, None)
            if field not in blank:
                blank.append(field)
            touched = True
        elif not bad and row.get(field) is not None and field != "merchant" and c["seen"] \
                and row[field] not in c["seen"] and not same:
            issues.setdefault(field, []).append(CONFLICT)
    state, months, round_ = _installment(cells)
    bad = any(issues.get(k) for k in ("installment", "installment_months", "installment_round"))
    junk = row.get("installment") not in (None, "") and lanes.normalise("installment", str(row["installment"])) is None
    if state != "doubt" and (bad or junk or (state == "none" and row.get("installment_months") is not None)):
        row.update(installment=None, installment_months=months, installment_round=round_)
        for k in ("installment", "installment_months", "installment_round"):
            issues.pop(k, None)
            if state == "none" and k not in blank:
                blank.append(k)
        if issues.pop("type", None):
            row["type"] = "할부" if state == "ok" else "일시불"
    elif junk:
        row["installment"] = None
        issues.setdefault("installment", []).append(DOUBT)
    if touched:
        settle(row, issuer)


def _counted(row, scope):
    """Hyundai counts neither refunds nor the all-zero point and discount lines."""
    if not str(scope).startswith("HYUNDAI"):
        return True
    used = row.get("original_amount")
    if used is not None and used < 0:
        return False
    if not used and not row.get("billed_principal") and re.search(r"(?:포인트사용|할인)$", tight(row.get("merchant") or "")):
        return False
    return used != 0 or row.get("billed_principal") != 0 or bool(row.get("fee"))


def _checks(rows, total, name, scope, field="billed_principal"):
    """Printed grand total and row count against the rows of its group."""
    out = []
    for metric, expected in ((field, total.get("sum")), ("rows", total.get("count"))):
        if expected is None:
            continue
        got = sum(_counted(r, scope) for r in rows) if metric == "rows" else None
        if metric != "rows" and all(r.get(metric) is not None for r in rows):
            got = sum(r[metric] for r in rows)
        out.append(dict(name=f"{name} {'건수' if metric == 'rows' else '금액'}", expected=expected, actual=got,
                        ok=got == expected, metric=None if metric == "rows" else metric, statement_scope=scope))
    return out


def recheck(result):
    """Recompute the parser's own sums after cells were filled or flagged."""
    errors = result.setdefault("errors", [])
    for c in result.get("checks", []):
        metric, expected = c.get("metric"), c.get("expected")
        if metric not in NUMERIC + ("billed_amount", "rows") or expected is None or c.get("ok"):
            continue
        rows = [r for r in result["rows"] if all(c.get(k) is None or r.get(k) == c[k]
                                               for k in ("page", "statement_scope", "card", "statement_month"))]
        known = [1 if metric == "rows" else r.get(metric) for r in rows]
        known = [0 if v is None and metric in r["confirmed_blank_fields"] else v for v, r in zip(known, rows)]
        if rows and all(v is not None for v in known):
            c["actual"] = sum(known)
            c["ok"] = c["actual"] == expected
            if c["ok"]:
                errors[:] = [e for e in errors if not e.startswith(c["name"])]


def _layout(doc, key, wanted):
    """Page, regions and rows for every wanted page, in order."""
    out, prior = {}, None
    for pg in doc["pages"]:
        if not pg.get("tokens") or pg.get("source") == "verified_text_layer" or not pg.get("image_path"):
            continue
        try:
            page, found, prior = lanes.locate(pg, key, prior)
        except (ValueError, KeyError, IndexError, ZeroDivisionError):
            continue
        out[pg["page"]] = (page, found if pg["page"] in wanted else [])
    return out


def supplement(doc, result):
    """Return result with second-chance readings merged in, or unchanged."""
    import ocr_worker
    issuer, mode = result.get("issuer"), getattr(ocr_worker, "_windows_local_mode", None)
    if mode is None or not mode.get() or issuer not in lanes.PROFILES:
        return result
    key = "SHINHAN_CORPORATE" if issuer == "SHINHAN" and corporate(doc) else issuer
    covered = set(result.get("covered_pages") or [])
    skip = {x["page"] for x in result.get("excluded_pages") or []} - covered
    wanted = {p["page"] for p in doc["pages"]} - skip
    if issuer not in ALIGN:
        wanted -= covered
    if not wanted:
        return result
    pages = _layout(doc, key, wanted)
    work = [v for v in pages.values() if v[1]]
    if not work:
        return result
    with ThreadPoolExecutor(2) as pool:
        jobs = [pool.submit(contextvars.copy_context().run, lanes.read_rows, page,
                            [r for v in found for r in v["rows"]]) for page, found in work]
        for (_, found), job in zip(work, jobs):
            try:
                done = job.result()
            except Exception:
                # The supplement is optional; its failure must not lose the base.
                done = False
            if not done:
                found.clear()
            # Point histories are dated too, but print no charge in any row.
            found[:] = [v for v in found if any(r["cells"]["billed_principal"]["value"] is not None
                                                for r in v["rows"] if not r.get("summary"))]
            # Tables under the grand total restate charges in another currency.
            closed = [v["region"]["top"] for v in found if v["region"]["total"] is not None]
            found[:] = [v for v in found if v["region"]["total"] is not None or not closed or v["region"]["top"] < closed[0]]
    if not any(found for _, found in pages.values()):
        return result
    every = [r for _, found in pages.values() for v in found for r in v["rows"] if not r.get("summary")]
    lanes.confirm_names(every)
    _confusable(every)
    _names(pages)
    _groups(pages, key, issuer)
    if issuer == "HYUNDAI":
        _attested(pages, result.get("verified_segments") or [])
    # Only the Hyundai core rules accept a year the user gives.
    told = result.setdefault("verified_segments", []) if issuer == "HYUNDAI" else []
    if _scanned(pages, doc.get("_scan_date"), doc.get("_ask_year") if issuer == "HYUNDAI" else None, told):
        result["scan_date"] = doc["_scan_date"].isoformat()
    if key == "SHINHAN_CORPORATE":
        # The personal-layout parser could only report its own missing headings.
        result["errors"] = []
        result["layout"] = "신한카드 법인 이용대금명세서"
    _merge(doc, result, pages, key, issuer, covered)
    if all(len(r.get("date") or "") == 10 for r in result["rows"]):
        result["errors"] = [e for e in result["errors"] if not e.startswith("거래일 연도 미표기")]
    if issuer not in TRUSTED:
        audit(result["rows"])
    recheck(result)
    return result


def _repeats(first, second, field):
    """Both row lists print the same purchases in the same order."""
    a, b = ([(r["cells"]["date"]["value"], r["cells"][field]["value"]) for r in rows] for rows in (first, second))
    if min(len(a), len(b)) < 5 or abs(len(a) - len(b)) > max(1, len(a) * .1):
        return False
    same = sum(m.size for m in SequenceMatcher(None, a, b, False).get_matching_blocks())
    # Worn digits and a torn line may differ; two real periods never agree so far.
    return same >= max(len(a), len(b)) * .6 and len(set(a)) >= 4


def _copies(groups, field):
    """Split a list printed twice under one total and mark every later copy."""
    out = []
    for items, total in groups:
        cut = next((i for i, r in enumerate(items) if i and r.get("after_sub") and _repeats(items[:i], items[i:], field)), None) \
            if total else None
        for part in (items[:cut], items[cut:]) if cut else (items,):
            twin = next((g for g, t in out if t and total and t["sum"] == total["sum"] is not None
                         and not g[0].get("copy") and _repeats(g, part, field)), None)
            if twin:
                # The heading with the period may stand over the first copy only.
                window = next((r["window"] for r in twin if r["window"]), None)
                for r in part:
                    r.update(copy=(twin[0]["page"], twin[-1]["page"]), twin=twin[0], window=r["window"] or window)
            out.append((part, total))
    return out


def _groups(pages, key, issuer):
    """Collect statement groups, then assign scope and window, and prove sums."""
    field = "gross" if key == "SHINHAN_CORPORATE" else "billed_principal"
    groups, rows = [], []
    for number, (page, found) in pages.items():
        own = window_of(page.tokens, issuer)
        if issuer == "HYUNDAI" and not found and rows:
            # The closing total can fall alone on the page after its last row.
            lone = _lone_total(page)
            if lone:
                groups.append((rows, lone))
                rows = []
        for v in found:
            subs = corporate_totals(page, v) if key == "SHINHAN_CORPORATE" else []
            for before, r in zip([{}, *v["rows"]], v["rows"]):
                if r.get("summary"):
                    continue
                r["after_sub"] = bool(before.get("summary"))
                while subs and subs[0]["y"] < r["y"]:
                    groups.append((rows, subs.pop(0)))
                    rows = []
                r.update(page=number, window=own, worn=v["fit"][1] == "fax")
                rows.append(r)
            total = next((r for r in v["rows"] if r.get("total")), None)
            if total and key != "SHINHAN_CORPORATE":
                c, count = total["cells"]["billed_principal"], lanes._COUNT.search(total["text"])
                subs = [dict(sum=c["value"], ok=c["ok"], count=int(count[1]) if count else None)]
            for sub in subs:
                groups.append((rows, sub))
                rows = []
    groups.append((rows, None))
    # Some issuers repeat one statement total at the foot of each of its pages;
    # a group that already holds every counted row is the same paper scanned twice.
    merged = []
    for items, total in groups:
        last = merged[-1][1] if merged else None
        if total and last and total["sum"] is not None and (total["sum"], total["count"]) == (last["sum"], last["count"]) \
                and _sum(merged[-1][0], field) != total["sum"] \
                and not (total["count"] and len(merged[-1][0]) >= total["count"]):
            merged[-1][0].extend(items)
        else:
            merged.append((items, total))
    for serial, (items, total) in enumerate(_copies(merged, field), 1):
        own = {r["page"] for r in items}
        # A finished statement never lends its window to the next one.
        known = next((r["window"] for r in items if r["window"]), None)
        for r in items:
            known = r["window"] = r["window"] or known
            r["scope"] = f"{issuer}:lane:{serial}"
        _misplaced(items)
        lanes.prove(items, None)
        if not total or not items:
            _wear(items, False)
            continue
        got = _sum(items, field)
        if got is not None and got == total["sum"] and total["count"] in (None, len(items)):
            for r in items:
                r["cells"][field]["ok"] = r["cells"][field]["ok"] or not r["cells"][field]["blank"]
            _wear(items, True)
        else:
            _wear(items, False)
        if got != total["sum"] and not total["ok"]:
            # An unconfirmed printed total proves nothing and refutes nothing.
            total = dict(total, sum=None)
        for r in items:
            r["control"] = dict(total, scope=r["scope"], pages=sorted(own))


def _statement(row):
    """Copies of one list are one statement when its year is settled."""
    return (row.get("twin") or row)["scope"]


def _attested(pages, segments):
    """Give a statement printing no period the month the user attested for it.

    A segment belongs to one statement: the one starting on its page, else the
    one containing it. Other statements stay without a year.
    """
    groups = {}
    for _, found in pages.values():
        for v in found:
            for r in v["rows"]:
                if not r.get("summary"):
                    groups.setdefault(_statement(r), []).append(r)
    spans = [(min(r["page"] for r in g), max(r["page"] for r in g), g) for g in groups.values()]
    firsts, before = {a for a, _, _ in spans}, 0
    for first, last, items in spans:
        own = [s for s in segments if s["start_page"] == first] or \
            [s for s in segments if before < s["start_page"] <= last and s["start_page"] not in firsts]
        before = last
        if own and not any(r["window"] for r in items):
            for r in items:
                r["attested"] = own[0]


def _scanned(pages, scan, ask=None, told=()):
    """Date statements printing no year: by the user, else by the scan day.

    One statement spans weeks, so its rows are placed together: the widest
    empty stretch of the calendar marks its start, and its last day is the
    latest one before the scan. Row by row, a late scan breaks January papers.
    ask(questions) returns the year of each last day, None to leave it here;
    an answer joins told as the month the user attested for that statement.
    """
    groups, used, open_ = {}, False, []
    for _, found in pages.values():
        for v in found:
            for r in v["rows"]:
                if not r.get("summary"):
                    groups.setdefault(_statement(r), []).append(r)
    for items in groups.values():
        if any(r["window"] or r.get("attested") for r in items):
            continue
        days = {}
        for r in items:
            c = r["cells"]["date"]
            if _yearless(r["cells"]):
                try:
                    days.setdefault((date(2024, int(c["value"][:2]), int(c["value"][2:])) - date(2024, 1, 1)).days, []).append(r)
                except ValueError:
                    continue
        order = sorted(days)
        if sum(map(len, days.values())) < 3:
            continue
        gap, last = max(((order[(i + 1) % len(order)] - d) % 366 or 366, d) for i, d in enumerate(order))
        if 366 - gap > 75:
            continue

        def on(year, r):
            v = r["cells"]["date"]["value"]
            try:
                return date(year, int(v[:2]), int(v[2:]))
            except ValueError:
                return None
        today = scan or date.today()
        ends = [d for d in (on(y, days[last][0]) for y in range(today.year, today.year - 9, -1)) if d and d <= today]
        end = ends[0] if scan and ends else None
        first = order[(order.index(last) + 1) % len(order)]
        name = lambda d: (date(2024, 1, 1) + timedelta(days=d)).isoformat()[5:]
        numbers = sorted({r["page"] for r in items})
        open_.append((items, days, last, end, on, dict(pages=[numbers[0], numbers[-1]], first=name(first), last=name(last),
                                                       auto=end and end.year, years=[d.year for d in ends[:6]])))
    answers = ask([q[-1] for q in open_]) if ask and open_ else []
    for k, (items, days, last, end, on, question) in enumerate(open_):
        year = answers[k] if isinstance(answers, list) and len(answers) == len(open_) else None
        if year in question["years"] and year != question["auto"]:
            taken = {s["start_page"] for s in told}
            page = next((n for n in sorted({r["page"] for r in items}) if n not in taken), None)
            if page is not None:
                told.append(dict(start_page=page, statement_month=f"{year}-{question['last'][:2]}", transaction_year=None, attestation=True))
                for r in items:
                    r["attested"] = told[-1]
            # An answer that cannot be recorded must not fall back to another year.
            continue
        for d, rows in days.items():
            for r in rows:
                own = on(end.year - (d > last), r) if end else None
                if own:
                    r["by_scan"], used = own.isoformat(), True
    return used


def _yearless(cells):
    """A sure month/day of a purchase this statement is the first to bill."""
    c = cells["date"]
    state, _, round_ = _installment(cells)
    return c["ok"] and len(c["value"] or "") == 4 and state != "doubt" and (round_ or 1) < 2


def _user_date(cells, segment):
    """Full date of one printed month/day under an attested statement month."""
    c = cells["date"]
    # An older installment keeps its purchase date, which this month cannot prove.
    if not _yearless(cells):
        return None
    y, m = map(int, segment["statement_month"].split("-"))
    end = date(y, m, monthrange(y, m)[1])
    found = lanes.dated(c["value"], (date(*_month(y, m, -2), 1), end))
    if not found or found > end or segment["transaction_year"] not in (None, found.year):
        return None
    return found.isoformat()


def _lone_total(page):
    for t in page.tokens:
        m = re.fullmatch(r"총합계(\d+)건", tight(t["t"]))
        if m:
            y = t["y"]
            values = [amount(u["t"]) for u in sorted(lanes._line(page.tokens, y), key=lambda u: u["x0"]) if "," in u["t"]]
            if values and values[0]:
                return dict(sum=values[0], ok=False, count=int(m[1]))
    return None


def _sum(rows, field):
    values = [0 if r["cells"][field]["blank"] else r["cells"][field]["value"] for r in rows]
    return sum(values) if values and None not in values else None


def corporate_totals(page, found):
    out = []
    for y in cluster([t["y"] for t in page.tokens if "카드소계" in tight(t["t"])], .005):
        if not found["region"]["top"] < y < found["region"]["bottom"]:
            continue
        text = tight("".join(t["t"] for t in lanes._line(page.tokens, y)))
        m = _CARD_TOTAL.search(text)
        out.append(dict(y=y, count=int(m[1]) if m else None, sum=amount(m[2]) if m else None, ok=bool(m)))
    return out


def _merge(doc, result, pages, key, issuer, covered):
    rows, errors = result["rows"], result.setdefault("errors", [])
    physical = {p["page"]: p for p in result.get("physical_pages") or []}
    required = set(result.get("physical_required_pages") or [])
    controls = {}
    merged = {}
    for r in rows:
        merged.setdefault(r.get("page"), []).append(r)
    for number, (page, found) in pages.items():
        items = [r for v in found for r in v["rows"] if not r.get("summary")]
        if not items:
            continue
        fresh = [to_row(r, number, issuer, key, r["window"], r["scope"]) for r in items]
        old, pairs = merged.get(number, []), [(1, 1)]
        added = not old
        if old:
            pairs = align(old, items)
            whole = []
            for a, b in pairs:
                if b is None:
                    whole.append(a)
                    continue
                new = fresh[next(i for i, r in enumerate(items) if r is b)]
                if a is None:
                    # Only a dated row with an amount is a missed purchase.
                    if issuer not in TRUSTED and b["dated"] and new["billed_principal"] is not None:
                        for k in ("statement_scope", "statement_month", "statement_month_basis",
                                  "usage_period_end_month", "printed_statement_month", "payment_month"):
                            if old[0].get(k) is not None:
                                new[k] = old[0][k]
                        whole.append(new)
                        added = True
                else:
                    overlay(a, b, new, issuer)
                    whole.append(a)
            # A missed row just added is matched to itself from here on.
            made = {id(b): new for b, new in zip(items, fresh)}
            pairs = [(a or made[id(b)], b) if a or b and b["dated"] else (a, b) for a, b in pairs]
            if issuer == "HYUNDAI":
                for a in whole:
                    a["statement_scope"] = items[0]["scope"]
                for a, b in pairs:
                    if b is not None and isinstance(a, dict):
                        a["statement_scope"] = b["scope"]
        else:
            whole = fresh
            covered.add(number)
            errors[:] = [e for e in errors if not e.startswith((f"{number}쪽:", f"원본 {number}쪽:"))]
        if not old or issuer == "HYUNDAI":
            for r in items:
                if r.get("control"):
                    controls.setdefault(r["control"]["scope"], r["control"])
        copied = [(a, b["copy"]) for a, b in (pairs if old else zip(fresh, items)) if b is not None and b.get("copy") and a]
        for a, (first, last) in copied:
            where = f"{first}쪽" if first == last else f"{first}~{last}쪽"
            a["note"] = " / ".join(filter(None, (a.get("note"), f"{COPY}: {where}에 이미 있는 거래")))
        if copied:
            errors.append(f"{number}쪽: {where}의 거래 목록이 한 번 더 인쇄되어 {len(copied)}행이 중복입니다.")
        lost = [x for v in found for x in lost_rows(page, v["rows"])]
        for above, y in reversed(lost):
            at = next((i for i, (a, b) in enumerate(pairs) if b is above), None) if old else None
            # A row only the parser found may be the very line missing here.
            if old and (at is None or at + 1 < len(pairs) and pairs[at + 1][1] is None):
                continue
            base = (pairs[at][0] if old else None) or fresh[next(i for i, r in enumerate(items) if r is above)]
            place = next((i for i, r in enumerate(whole) if r is base or r["source"] == base["source"]), None)
            if place is None:
                continue
            whole.insert(place + 1, _lost_row(number, y, whole[place]))
            errors.append(f"{number}쪽 y={y:.5f}: {LOST}")
            added = True
        merged[number] = whole
        required.add(number)
        if issuer in TRUSTED and old and not added:
            continue
        if added or number not in physical:
            physical.pop(number, None)
            marks = all(proven(page, v["region"], v["rows"]) for v in found if any(not r.get("summary") for r in v["rows"]))
            if marks and len(whole) == len(items) and all(a and b for a, b in pairs):
                for i, r in enumerate(whole):
                    r["physical_row_id"] = f"{number}:compact:lane{i + 1}" if issuer == "HYUNDAI" else f"{number}:lane{i + 1}"
                    r["page"] = number
                physical[number] = dict(page=number, row_ids=[r["physical_row_id"] for r in whole], adjustment_row_ids=[
                    r["physical_row_id"] for r in result.get("adjustments") or [] if r.get("page") == number
                    and r.get("physical_row_id")])
            else:
                for r in whole:
                    r.pop("physical_row_id", None)
                errors.append(f"{number}쪽: 날짜 칸의 인쇄 줄 수와 읽은 거래 {len(whole)}행이 일치하는지 확인이 필요합니다.")
        if all(not r["field_issues"].get(k) for r in whole for k in ("date", "merchant", "original_amount", "billed_principal")):
            errors[:] = [e for e in errors if not re.match(rf"{number}쪽 (원문 )?거래 ?(연도|필수)", e)]
    result["rows"] = [r for n in sorted(merged, key=lambda v: v or 0) for r in merged[n]]
    result["covered_pages"] = sorted(covered)
    result["unread_pages"] = [x for x in result.get("unread_pages") or [] if x["page"] not in covered]
    result["physical_pages"] = [physical[n] for n in sorted(physical)]
    result["physical_required_pages"] = sorted(required)
    if issuer == "HYUNDAI" and controls:
        # That parser takes the whole file for one statement with one total.
        for c in [c for c in result["checks"] if not c.get("ok")]:
            result["checks"].remove(c)
            errors[:] = [e for e in errors if not e.startswith(c["name"])]
    for scope, c in controls.items():
        # A statement may span pages both readers handled: one shared scope.
        former = {r.get("statement_scope") for r in result["rows"] if r["page"] in c["pages"]} - {scope, None}
        former = {v for v in former if ":lane:" not in v}
        if all(r["page"] in c["pages"] for r in result["rows"] if r.get("statement_scope") in former):
            for v in result["rows"] + result["checks"] + (result.get("adjustments") or []):
                if v.get("statement_scope") in former:
                    v["statement_scope"] = scope
        mine = [r for r in result["rows"] if r.get("statement_scope") == scope]
        name = f"{'·'.join(map(str, c['pages']))}쪽 인쇄 합계({scope.rsplit(':', 1)[1]})"
        new = _checks(mine, c, name, scope, "original_amount" if key == "SHINHAN_CORPORATE" else "billed_principal")
        # The parser compared the same printed total with one page only.
        for old in [v for v in result["checks"] if not v.get("ok") and v.get("page") in c["pages"]
                    and v.get("expected") == c["sum"] is not None and any(n["ok"] for n in new)]:
            result["checks"].remove(old)
            errors[:] = [e for e in errors if not e.startswith(old["name"])]
        result["checks"].extend(new)
        errors.extend(f"{v['name']} 불일치 (인쇄 {v['expected']}, 읽음 {v['actual']})" for v in new if not v["ok"])
