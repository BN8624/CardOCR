"""Second-chance reader for card tables the issuer parsers skip or leave blank.

Column positions come from fitting known printed column profiles to the actual
date/amount tokens, so a continued page without a heading can still be read.
A cell is confirmed only when two different OCR engines give the same value,
or when printed arithmetic proves an already repeated reading. Everything else
stays a flagged candidate. Nothing is ever solved from a total.
"""
from __future__ import annotations
import re
from datetime import date, timedelta
from pathlib import Path
from statistics import median
from threading import Lock

from card_table import Table, amount, clean, cluster, tight
from windows_ocr import compact, read_windows, uncovered_ink

# anchors: (edge, x); lanes: field -> (left, right) in the same page fraction.
PROFILES = {
    "HYUNDAI": {
        "compact": (
            dict(date=("l", .069), merchant=("l", .229), original_amount=("r", .522),
                 rate=("r", .633), benefit_amount=("r", .730), billed_principal=("r", .802)),
            dict(date=(.055, .0985), card=(.0985, .223), merchant=(.223, .450), original_amount=(.450, .530),
                 installment=(.531, .592), rate=(.593, .645), benefit_amount=(.655, .7365),
                 billed_principal=(.738, .812), remaining=(.815, .884), fee=(.886, .955))),
        "mobility": (
            dict(date=("l", .092), original_amount=("r", .431), installment=("c", .469), rate=("r", .567),
                 benefit_amount=("r", .646), billed_principal=("r", .724), fee=("r", .881)),
            dict(date=(.080, .136), card=(.136, .2573), merchant=(.2573, .363), original_amount=(.364, .440),
                 installment=(.441, .495), rate=(.500, .576), benefit_amount=(.585, .655),
                 billed_principal=(.656, .735), remaining=(.745, .815), fee=(.825, .895))),
        "fax": (
            dict(date=("c", .113), card=("c", .197), merchant=("l", .263), original_amount=("r", .529),
                 installment=("c", .545), rate=("c", .580), benefit_amount=("c", .647),
                 billed_principal=("r", .753), remaining=("c", .836), fee=("c", .912)),
            dict(date=(.080, .142), card=(.143, .255), merchant=(.256, .470), original_amount=(.455, .5315),
                 installment=(.5315, .556), rate=(.556, .612), benefit_amount=(.615, .675),
                 billed_principal=(.680, .768), remaining=(.775, .858), fee=(.868, .935))),
        "ruled": (
            dict(date=("c", .126), card=("c", .208), billed_principal=("c", .729),
                 benefit_amount=("c", .652), remaining=("c", .806), fee=("c", .875)),
            dict(date=(.085, .160), card=(.160, .255), merchant=(.255, .419), original_amount=(.419, .489),
                 installment_months=(.489, .519), installment_round=(.535, .560), rate=(.570, .610),
                 benefit_amount=(.620, .686), billed_principal=(.690, .768), remaining=(.775, .840),
                 fee=(.845, .910))),
    },
    "SHINHAN": {
        "monthly": (
            dict(date=("l", .0525), card=("l", .114), merchant=("l", .160), original_amount=("r", .399),
                 installment=("c", .433), billed_principal=("r", .534), benefit_amount=("r", .740),
                 remaining=("r", .824)),
            dict(date=(.040, .108), card=(.108, .1585), merchant=(.1585, .345), original_amount=(.345, .408),
                 installment=(.411, .465), billed_principal=(.468, .5435), fee=(.5445, .620),
                 benefit_type=(.622, .688), benefit_amount=(.690, .752), remaining=(.756, .834))),
    },
    # Three printed lines per purchase: a third lane value selects the line.
    "SHINHAN_CORPORATE": {
        "stacked": (
            dict(date=("l", .233), approval_no=("l", .315), business=("l", .413), billed_principal=("r", .6615)),
            dict(date=(.222, .300, 0), approval_no=(.303, .385, 0), card=(.100, .228, -1),
                 merchant=(.372, .520, -1), gross=(.560, .672, 0), installment=(.676, .735, -1),
                 fee=(.828, .908, -1), remaining=(.690, .745, 1), billed_principal=(.828, .908, 1))),
    },
    "SAMSUNG": {
        "detail": (
            dict(date=("l", .055), card=("l", .096), merchant=("l", .157), original_amount=("r", .424),
                 billed_principal=("r", .599), benefit_type=("l", .730), benefit_amount=("r", .857),
                 points=("r", .943)),
            dict(date=(.045, .0935), card=(.0935, .148), merchant=(.1505, .365), original_amount=(.366, .431),
                 installment=(.490, .532), billed_principal=(.535, .604), fee=(.606, .664),
                 remaining=(.666, .717), benefit_type=(.719, .795), benefit_amount=(.797, .859),
                 points=(.903, .948))),
    },
    "NH": {
        "detail": (
            dict(date=("l", .056), original_amount=("r", .463), benefit=("r", .547), installment=("r", .577),
                 billed_principal=("r", .683), fee=("c", .740), remaining=("r", .936)),
            dict(date=(.045, .0935), merchant=(.0935, .385), original_amount=(.386, .4655),
                 installment=(.5485, .580), billed_principal=(.600, .690), fee=(.692, .750),
                 remaining=(.860, .940))),
    },
}
# Card and merchant text touch here; the boundary is the emptiest column.
JOINED = {"mobility"}
NUMBERS = {"gross", "original_amount", "billed_principal", "fee", "benefit_amount", "remaining", "points"}
INTS = {"installment_months", "installment_round"}
_DATE = re.compile(r"^\D?((?:(?:20)?\d{2}[./\-])?\d{1,2}[./\-]\d{2})(?!\d)")
_TOTAL = re.compile(r"총합[계게겨]?|이용금액합계|총계")
_SUB = re.compile(r"[합함][계게겨]|[소][계게겨]|총계")
_COUNT = re.compile(r"(?<!\d)(\d{1,4})건")


def digits(text):
    """Printed month/day (or yy/mm/dd) as digits, separators ignored."""
    v = re.sub(r"[^0-9]", "", str(text or ""))
    if len(v) == 8 and v.startswith("20"):
        v = v[2:]
    if len(v) not in (4, 6):
        return None
    mo, d = int(v[-4:-2]), int(v[-2:])
    try:
        date(2000 + int(v[:2]) if len(v) == 6 else 2000, mo, d)
    except ValueError:
        return None
    return v


def _installment(text):
    if tight(text) in ("0", "00/00", "0000"):
        return "0/0"
    m = re.fullmatch(r"(\d{1,2})[/／](\d{1,2})", tight(text))
    if not m:
        return None
    a, b = int(m[1]), int(m[2])
    return f"{a}/{b}" if (a == b == 0) or 1 <= b <= a <= 60 else None


def _integer(text):
    v = tight(text)
    return int(v) if re.fullmatch(r"\d{1,2}", v) else None


def normalise(field, text):
    if field == "date":
        return digits(text)
    if field in NUMBERS:
        # The printed won mark is often misread; the digits are not touched.
        return amount(re.sub(r"(?<=\d)\s*[원뭔웬윈]$", "", clean(text or "")))
    if field == "approval_no":
        v = tight(text)
        return v if re.fullmatch(r"\d{5,10}", v) else None
    if field == "card" and "*" in str(text):
        # Masking stars are read differently each time; the digits identify it.
        v = re.sub(r"\D", "", str(text))
        return f"{v[:4]}-{v[4:6]}**-****-{v[6:]}" if len(v) == 10 else None
    if field == "installment":
        return _installment(text)
    if field in INTS:
        return _integer(text)
    return compact(clean(text or "")) or None


def date_tokens(tokens):
    return [t for t in tokens if t["x0"] < .3 and _DATE.match(tight(t["t"]))]


def _line(tokens, y, tol=.0045):
    return sorted((t for t in tokens if abs(t["y"] - y) < tol), key=lambda t: t["x0"])


def fit(tokens, ys, profiles, prior=None):
    """Best (score, name, scale, shift) of the printed column profiles."""
    import numpy as np
    lines = [_line(tokens, y) for y in ys]
    lines = [v for v in lines if v]
    if not lines:
        return None
    best = None
    scales = np.arange(.94, 1.0601, .01)
    shifts = np.arange(-.07, .0701, .002)
    for name, (anchors, _) in profiles.items():
        if prior and name != prior[1]:
            continue
        use = scales if prior is None else np.array([prior[2]])
        # How many printed tokens of the dated lines sit on a profile edge.
        owner = [(i, t) for i, row in enumerate(lines) for t in row]
        near, paid = None, None
        for field, (edge, x) in anchors.items():
            target = use[:, None] * x + shifts[None, :]
            xs = np.array([t["x0"] if edge == "l" else t["x1"] if edge == "r" else t["x"] for _, t in owner])
            gap = np.abs(xs[:, None, None] - target[None])
            near = gap if near is None else np.minimum(near, gap)
            if field == "billed_principal":
                paid = np.array([gap[[k for k, (i, _) in enumerate(owner) if i == n]].min(0) < .0075
                                 for n in range(len(lines))]).mean(0)
        hit = (near < .0075).mean(0) * (paid >= .5)
        pull = np.minimum(near, .0075).mean(0) / .0075
        quality = hit - pull * .2
        i, j = np.unravel_index(int(quality.argmax()), quality.shape)
        found = (float(quality[i, j]), name, float(use[i]), float(shifts[j]), float(hit[i, j]))
        if best is None or found > best:
            best = found
    return best


def lanes_of(fitted, profiles):
    _, name, scale, shift = fitted[:4]
    return {k: (max(0., v[0] * scale + shift), min(1., v[1] * scale + shift), *v[2:])
            for k, v in profiles[name][1].items()}


def _label(tokens, y, limit, tol=.0045):
    return tight("".join(t["t"] for t in _line(tokens, y, tol) if t["x"] < limit))


def regions(tokens):
    """Table stretches between headings and grand totals, top to bottom."""
    dates = date_tokens(tokens)
    if not dates:
        return []
    marks = []
    for y in cluster([t["y"] for t in tokens], .004):
        line = _line(tokens, y)
        left = tight("".join(t["t"] for t in line if t["x"] < .36))
        whole = tight("".join(t["t"] for t in line))
        if "가맹점" in whole and ("이용금" in whole or "이용일" in whole) or "가맹점명/" in whole:
            marks.append((y, "head"))
        elif _TOTAL.search(left) and not any(_DATE.match(tight(t["t"])) for t in line[:1]):
            marks.append((y, "total"))
    edges = [(0., "head")] + marks + [(1., "end")]
    out = []
    for (a, kind), (b, closing) in zip(edges, edges[1:]):
        ys = cluster([t["y"] for t in dates if a < t["y"] < b], .005)
        if kind == "head" and ys:
            out.append(dict(top=a, bottom=b, total=b if closing == "total" else None, dates=ys))
    return out


def _inside(tokens, lo, hi, top, bottom):
    return [t for t in tokens if top <= t["y"] < bottom and lo <= t["x"] < hi
            and t["x0"] >= lo - .012 and t["x1"] <= hi + .012]


def _join(items, height):
    """Left-to-right text of (possibly wrapped) items with x, y and text."""
    rows = []
    for t in sorted(items, key=lambda t: t["y"]):
        if rows and t["y"] - rows[-1][-1]["y"] < height:
            rows[-1].append(t)
        else:
            rows.append([t])
    return " ".join(" ".join(t["t"] for t in sorted(r, key=lambda t: t["x"])) for r in rows)


class Page:
    """One rectified page: row strips, printed tokens and both engines."""

    def __init__(self, page):
        import cv2
        import numpy as np
        self.number = page["page"]
        self.tab = Table(page)
        self.tokens = self.tab.ts
        self.folder = str(Path(page["image_path"]).parent)
        # Column rules are taller than any printed character; only they go.
        tall = cv2.morphologyEx((self.tab.img < 200).astype("uint8"), cv2.MORPH_OPEN,
                                np.ones((max(20, int(self.tab.h * .021)), 1), np.uint8))
        self.image = self.tab.img.copy()
        self.image[cv2.dilate(tall, np.ones((1, 3), np.uint8)) > 0] = 255

    def part(self, rows):
        """Move the card/merchant boundary to the emptiest nearby column."""
        import numpy as np
        h, w = self.image.shape
        edge = rows[0]["lanes"]["merchant"][0]
        a, b = int((edge - .005) * w), int((edge + .005) * w)
        ink = sum((self.image[int(r["top"] * h):int(r["bottom"] * h), a:b] < 170).sum(0) for r in rows if r["dated"])
        free = np.flatnonzero(ink <= ink.min() + 1)
        x = (a + free[abs(free - (b - a) / 2).argmin()]) / w
        for r in rows:
            r["lanes"] = dict(r["lanes"], card=(r["lanes"]["card"][0], x), merchant=(x, r["lanes"]["merchant"][1]))
            r["apart"] = True

    def strip(self, row):
        h = self.tab.h
        return self.image[max(0, int(row["top"] * h)):min(h, int(row["bottom"] * h))]

    def rows_in(self, region, lanes):
        """Dated lines plus undated principal lines that are not subtotals."""
        ys, out = region["dates"], []
        pitch = median(b - a for a, b in zip(ys, ys[1:])) if len(ys) > 1 else .015
        lo, hi = lanes["billed_principal"][:2]
        if "gross" in lanes:
            flat = {k: (*v[:2], max(v[2], 0)) for k, v in lanes.items()}
            for y in ys:
                # A purchase cut by the page end prints its first two lines as one.
                cut = any("*" in t["t"] and t["x0"] < lanes["card"][1] for t in _line(self.tokens, y))
                lanes_here = flat if cut else lanes
                out.append(dict(y=y, dated=True, top=y - pitch * .43, bottom=y + pitch * .43,
                                step=pitch * .28, lanes=lanes_here))
            return out
        left = lanes["original_amount"][0]
        seen = [dict(y=y, dated=True) for y in ys]
        for y in cluster([t["y"] for t in self.tokens if lo <= t["x"] < hi
                          and amount(t["t"]) is not None and region["top"] < t["y"] < region["bottom"]], .005):
            if any(abs(y - r["y"]) < min(.3 * pitch, .009) for r in seen):
                continue
            if y < ys[0] - 1.6 * pitch or (region["total"] is None and y > ys[-1] + 1.6 * pitch):
                continue
            text = _label(self.tokens, y, left)
            if text:
                seen.append(dict(y=y, dated=False, summary=bool(_SUB.search(text)) or "건" in text, text=text))
        for y in cluster([t["y"] for t in self.tokens if t["x"] < left and _SUB.search(tight(t["t"]))
                          and region["top"] < t["y"] < region["bottom"] + .002], .005):
            if not any(abs(y - r["y"]) < .005 for r in seen):
                seen.append(dict(y=y, dated=False, summary=True, text=_label(self.tokens, y, left)))
        if region["total"] is not None:
            y = region["total"]
            seen = [r for r in seen if r["dated"] or abs(r["y"] - y) >= .005]
            seen.append(dict(y=y, dated=False, summary=True, total=True, text=_label(self.tokens, y, left)))
        seen.sort(key=lambda r: r["y"])
        for i, r in enumerate(seen):
            before = r["y"] - seen[i - 1]["y"] if i else pitch
            after = seen[i + 1]["y"] - r["y"] if i + 1 < len(seen) else pitch
            r["top"] = r["y"] - min(before, pitch * 1.1) / 2
            r["bottom"] = r["y"] + min(after, pitch * 1.1) / 2
            r["lanes"] = lanes
            out.append(r)
        return out

    @staticmethod
    def band(row, field):
        """Vertical extent of a cell as page fractions."""
        lane = row["lanes"][field]
        if len(lane) < 3:
            return row["top"], row["bottom"]
        mid = row["y"] + lane[2] * row["step"]
        return max(row["top"], mid - row["step"] * .55), min(row["bottom"], mid + row["step"] * .55)

    def read(self, rows, scale):
        """Add one Windows reading of every row strip at the given (x, y) scale."""
        import cv2
        import numpy as np
        strips, sent, moved = {}, {}, {}
        for i, row in enumerate(rows):
            im, name = self.strip(row), f"{i:04}.png"
            if im.size and im.shape[0] >= 8:
                strips[name] = im if scale == (1, 1) else cv2.resize(
                    im, None, fx=scale[0], fy=scale[1], interpolation=cv2.INTER_CUBIC)
                sent[name] = strips[name]
                if row.get("apart"):
                    at = round(row["lanes"]["merchant"][0] * strips[name].shape[1])
                    gap = im.shape[0]
                    moved[name] = at, gap
                    sent[name] = np.insert(strips[name], [at] * gap, 255, axis=1)
        words = read_windows((self.folder, sent))
        for name, (at, gap) in moved.items():
            words[name] = [dict(v, x=v["x"] - gap) if v["x"] + v["w"] / 2 > at + gap / 2 else v
                           for v in words.get(name, [])]
        for i, row in enumerate(rows):
            name = f"{i:04}.png"
            row.setdefault("views", [])
            if name in words:
                row["views"].append((strips[name], words[name]))
        return bool(words)

    def windows(self, row, field, whole=False):
        lo, hi = row["lanes"][field][:2]
        out = []
        top, bottom = self.band(row, field)
        for im, words in row["views"]:
            w, size = im.shape[1], im.shape[0] / (row["bottom"] - row["top"])
            if len(row["lanes"][field]) > 2:
                words = [v for v in words if top - row["top"] <= (v["y"] + v["h"] / 2) / size < bottom - row["top"]]
            inside = [dict(t=v["text"], x=v["x"] + v["w"] / 2, y=v["y"] + v["h"] / 2) for v in words
                      if lo * w < v["x"] + v["w"] / 2 < hi * w]
            high = median([v["h"] for v in words] or [1])
            text = _join(inside, max(4, high * .6))
            if not whole or not _spill(im, lo * w, hi * w, words):
                out.append(text)
        return out

    def printed(self, row, field):
        lo, hi = row["lanes"][field][:2]
        found = _inside(self.tokens, lo, hi, *self.band(row, field))
        if row.get("apart") and field == "merchant":
            # The page detector joins the card name to the merchant.
            return "", 0.
        if field == "date":
            # The page detector often joins the card name to the date.
            for t in _line(self.tokens, row["y"], .006):
                m = _DATE.match(tight(t["t"])) if t["x0"] < hi else None
                if m:
                    return m[1], t["s"]
        return _join(found, .006), min([t["s"] for t in found], default=0.)

    def crops(self, row, field):
        """Tight text-line images of one cell, top to bottom; [] means no ink."""
        import cv2
        import numpy as np
        im = self.strip(row)
        h, w = im.shape
        lo, hi = row["lanes"][field][:2]
        top, bottom = (round((v - row["top"]) * self.tab.h) for v in self.band(row, field))
        cell, span = im[max(0, top):bottom, int(lo * w):int(hi * w)], None
        if len(row["lanes"][field]) > 2 and field == "merchant":
            # A wrapped name leaves its band; take whole lines around it.
            at = [round(v * self.tab.h) for v in self.band(row, field)]
            more = round((at[1] - at[0]) * .5)
            first = max(0, at[0] - more)
            cell = self.image[first:at[1] + more, int(lo * w):int(hi * w)]
            span = at[0] - first, at[1] - first
        if not cell.size:
            return []
        ink = (cell < 170).astype("uint8")
        rule = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, max(12, int(cell.shape[1] * .6))), np.uint8))
        ink = cv2.subtract(ink, rule)
        size = self.tab.h * .0022
        count, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
        keep = [k for k in range(1, count) if stats[k, 4] >= 6]
        if not any(stats[k, 3] >= size for k in keep):
            return []
        rowsum = np.isin(labels, keep).sum(1)
        spans = np.flatnonzero(np.diff(np.r_[0, (rowsum > 0).astype(int), 0])).reshape(-1, 2)
        bands = []
        for a, b in spans:
            if bands and a - bands[-1][1] <= max(2, size * .25):
                bands[-1][1] = b
            else:
                bands.append([a, b])
        out = []
        for a, b in bands:
            if b - a < size or span and min(b, span[1]) - max(a, span[0]) < (b - a) * .1:
                continue
            xs = np.flatnonzero(np.isin(labels[a:b], keep).any(0))
            piece = cell[max(0, a - 3):b + 3, max(0, xs[0] - 4):xs[-1] + 5]
            pad = max(3, (b - a) // 8)
            piece = cv2.copyMakeBorder(piece, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255)
            out.append(cv2.cvtColor(piece, cv2.COLOR_GRAY2BGR))
        return out


def _spill(im, left, right, words):
    """Ink in the lane that no Windows word covers, for every text line."""
    inside = [w for w in words if left < w["x"] + w["w"] / 2 < right]
    if not inside:
        return True
    groups = []
    for w in sorted(inside, key=lambda w: w["y"] + w["h"] / 2):
        mid = w["y"] + w["h"] / 2
        if groups and mid - groups[-1][0] < w["h"] * .6:
            groups[-1][1].append(w)
        else:
            groups.append((mid, [w]))
    return any(uncovered_ink(im, left, right, g) for _, g in groups)


_engine = None
_guard = Lock()


def recognise(images):
    global _engine
    from ocr_worker import make_engine, recognize_crops
    if not images:
        return []
    out = []
    with _guard:
        if _engine is None:
            _engine = make_engine(threads=2)
        for k in range(0, len(images), 48):
            out.extend(recognize_crops(_engine, images[k:k + 48]))
    return out


# Medial vowel pairs both engines confuse in condensed print: ㅔ/ㅐ, ㅖ/ㅒ, ㅟ/ㅝ.
_ALIKE = {5: 1, 7: 3, 16: 14}


def blur(name):
    """Name with look-alike vowels made equal."""
    out = []
    for ch in name:
        k = ord(ch) - 0xAC00
        if 0 <= k < 11172:
            vowel = k // 28 % 21
            ch = chr(ord(ch) + (_ALIKE.get(vowel, vowel) - vowel) * 28)
        out.append(ch)
    return "".join(out)


def _alike(name):
    return any(0 <= ord(ch) - 0xAC00 < 11172 and (ord(ch) - 0xAC00) // 28 % 21 in (1, 3, 5, 7, 14, 16) for ch in name)


_KEY = ("date", "merchant", "original_amount", "billed_principal")


def _settle(page, row, field):
    """Judge one cell from its RapidOCR reads and the Windows views so far."""
    cell = row["cells"][field]
    name = field == "merchant"
    seen = {normalise(field, t) for t in page.windows(row, field, name)} - {None}
    cell["seen"] = seen
    cell["views"] = page.windows(row, field, name)
    reads = cell["reads"]
    values = [v for v, _, _ in reads if v is not None]
    both = {v for v in values if v in seen}
    cell["ok"] = False
    if field in NUMBERS or field in INTS or field in ("date", "installment"):
        # A second, different Windows number needs both RapidOCR passes.
        if len(both) == 1:
            v = next(iter(both))
            if len(seen) == 1 or values.count(v) >= 2 and set(values) == {v}:
                cell.update(ok=True, value=v)
    elif len(both) == 1:
        v = next(iter(both))
        rival = any(len(o) == len(v) and any(a != b and blur(a) == blur(b) for a, b in zip(o, v))
                    for o in seen | set(values))
        # A name with look-alike vowels also needs the cell read by itself.
        if not rival and (len(reads) > 1 or field != "merchant" or not _alike(v)):
            cell.update(ok=True, value=v)
    if cell["ok"]:
        cell["text"] = next(t for v, t, _ in reads if v == cell["value"])
        return
    good = [r for r in reads if r[0] is not None]
    if good:
        cell["value"], cell["text"], cell["score"] = max(good, key=lambda r: r[2])
    cell["dual"] = len(values) >= 2 and len(set(values)) == 1 and min(s for _, _, s in good) >= .9
    # A lone zero or a valid printed date read twice is not a Hangul guess.
    if cell["dual"] and not seen and (cell["value"] == 0 or field in ("date", "installment")):
        cell["ok"] = True


def resolve(page, rows):
    """Fill row['cells'][field] with value, text, ok, blank and dual."""
    import cv2
    jobs, wait = [], []
    for row in rows:
        row["cells"] = {}
        for field in (["billed_principal"] if row.get("summary") else row["lanes"]):
            if field == "rate":
                continue
            text, score = page.printed(row, field)
            row["cells"][field] = dict(value=None, text="", score=0., ok=False, blank=False, dual=False,
                                       reads=[(normalise(field, text), text, score)])
            _settle(page, row, field)
            cell = row["cells"][field]
            if cell["ok"]:
                continue
            images = page.crops(row, field)
            if not images:
                cell["blank"] = not compact(text) and not any(compact(t) for t in page.windows(row, field))
                continue
            # Condensed Korean type is easier to tell apart when widened.
            for wide in (1, 1.6) if field == "merchant" else (1,):
                wait.append((row, field, len(images)))
                jobs.extend(im if wide == 1 else cv2.resize(im, None, fx=wide, fy=1, interpolation=cv2.INTER_CUBIC)
                            for im in images)
    reads, at = recognise(jobs), 0
    for row, field, n in wait:
        part = [(str(t).strip(), float(s)) for t, s in reads[at:at + n] if str(t).strip()]
        at += n
        text = " ".join(t for t, _ in part)
        row["cells"][field]["reads"].append((normalise(field, text), text, min([s for _, s in part], default=0.)))
    touched = {(id(row), field): (row, field) for row, field, _ in wait}
    for row, field in touched.values():
        _settle(page, row, field)
    for scale in ((3, 2), (1, 1)):
        again = [r for r in rows if any(not c["ok"] and not c["blank"] for f, c in r["cells"].items() if f in _KEY)]
        if not again or not page.read(again, scale):
            break
        chosen = {id(r) for r in again}
        for row, field in touched.values():
            if id(row) in chosen and not row["cells"][field]["ok"]:
                _settle(page, row, field)


def prove(rows, total):
    """Printed equations confirm repeated readings; they never supply one."""
    for row in rows:
        c = row["cells"]
        g, f, p = (c.get(k) for k in ("gross", "fee", "billed_principal"))
        if g and f and p and g["ok"] and f["ok"] and p["value"] is not None and g["value"] == f["value"] + p["value"]:
            p["ok"] = True
        a, b, d = (c.get(k) for k in ("original_amount", "billed_principal", "benefit_amount"))
        if not a or not b or a["value"] is None or b["value"] is None:
            continue
        less = d["value"] if d and d["value"] is not None and d["value"] < 0 else 0
        if a["value"] + less == b["value"] and (less == 0 or d["ok"] or d["dual"]):
            if a["ok"] or b["ok"] or (a["dual"] and b["dual"]):
                for cell in (a, b):
                    cell["ok"] = cell["ok"] or cell["dual"] or bool(cell["seen"] & {cell["value"]})
    cells = [r["cells"]["billed_principal"] for r in rows]
    if total and total["ok"] and cells:
        known = [c["value"] for c in cells if not c["blank"]]
        if all(v is not None for v in known) and sum(known) == total["value"]:
            for c in cells:
                c["ok"] = c["ok"] or not c["blank"]
            return True
    return False


def confirm_names(rows):
    """A name proven elsewhere in the statement supports the same clear read."""
    for field, need, score in (("merchant", 2, .95), ("card", 1, .9), ("benefit_type", 1, .9)):
        cells = [r["cells"][field] for r in rows if field in r["cells"]]
        good = {c["value"] for c in cells if c["ok"]}
        for c in cells:
            if c["ok"] or c["blank"]:
                continue
            clear = [(v, t, s) for v, t, s in c["reads"] if v is not None]
            if need == 1:
                # These few labels repeat on most rows, so one clear read suffices.
                clear = [q for q in clear if q[2] >= score and q[0] in good]
            if len({v for v, _, _ in clear}) == 1 and len(clear) >= need and clear[0][0] in good \
                    and max(s for _, _, s in clear) >= score:
                c.update(ok=True, value=clear[0][0], text=clear[0][1])


_FULL = re.compile(r"(20\d{2})(?:년|[./\-])(\d{1,2})(?:[월원]|[./\-])(\d{1,2})(?:일|\.)?")


def period(tokens):
    """The printed purchase window; a cash-advance window is never used."""
    for y in cluster([t["y"] for t in tokens if t["y"] < .45], .004):
        line = tight("".join(t["t"] for t in _line(tokens, y)))
        if "이용기간" not in line and "일시불" not in line:
            continue
        cash = re.search(r"단기카드대출|현금서비스", line)
        if cash and not re.search(r"일시불|할부", line[:cash.start()]):
            continue
        found = _FULL.findall(line[:cash.start()] if cash else line)
        if len(found) < 2:
            continue
        try:
            a, b = (date(*map(int, v)) for v in found[:2])
        except ValueError:
            continue
        if 20 <= (b - a).days <= 62:
            return a, b
    return None


def dated(value, window, round_=0):
    """Full date for printed month/day, only when the window leaves one year."""
    if value is None:
        return None
    if len(value) == 6:
        try:
            return date(2000 + int(value[:2]), int(value[2:4]), int(value[4:]))
        except ValueError:
            return None
    if not window:
        return None
    a, b = window
    back = max(0, (round_ or 1) - 1)
    # Late postings precede the window; annual fees are dated just after it.
    lo = a - timedelta(days=31 * back + 100)
    hi = b - timedelta(days=28 * back - 31) if back else b + timedelta(days=7)
    hits = []
    for year in range(lo.year, hi.year + 1):
        try:
            d = date(year, int(value[:2]), int(value[2:]))
        except ValueError:
            continue
        if lo <= d <= hi:
            hits.append(d)
    return hits[0] if len(hits) == 1 else None


def locate(source, issuer, prior=None):
    """(Page, table stretches with rows, prior) without any recognition."""
    page = Page(source)
    profiles, out = PROFILES[issuer], []
    for region in regions(page.tokens):
        found = fit(page.tokens, region["dates"], profiles)
        weak = found is None or found[4] < .55 or len(region["dates"]) < 4
        if weak and prior:
            again = fit(page.tokens, region["dates"], profiles, prior)
            if again and again[4] >= .5:
                found, weak = again, False
        if found is None or (weak and found[4] < .6):
            continue
        rows = page.rows_in(region, lanes_of(found, profiles))
        if found[1] in JOINED:
            page.part(rows)
        out.append(dict(region=region, fit=found, rows=rows))
        prior = found
    return page, out, prior


def read_rows(page, rows):
    """Read and judge every cell; False when Windows OCR gave nothing."""
    if not rows or not page.read(rows, (1.5, 1)):
        return False
    resolve(page, rows)
    return True


def read_page(source, issuer, prior=None):
    page, out, prior = locate(source, issuer, prior)
    return page, out if read_rows(page, [r for v in out for r in v["rows"]]) else [], prior
