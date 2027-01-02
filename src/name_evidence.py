"""Character-level evidence for merchant names located by lane_reader.

Both engines can return the same wrong syllable (ㅗ/ㅛ, ㅐ/ㅔ, 흥/홍), so their
agreement alone does not confirm a name. Each name image is read in six
renderings; the name must survive most of them without a strong look-alike and
without a one-letter twin elsewhere in the statement. Latin-only names are
judged by the multilingual model shipped inside the rapidocr wheel, because
Windows Korean OCR cannot read them. Names are never corrected from a list.
"""
from __future__ import annotations
import hashlib
import math
import re
from collections import Counter, namedtuple
from difflib import SequenceMatcher
from pathlib import Path
from threading import Lock

from windows_ocr import compact

RENDERINGS = 6
LATIN_SHA256 = "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884"
# rival: strongest other character; near: median strongest one-letter variant;
# vowel: strongest look-alike vowel; sure: third-lowest minimum probability.
# lead: (median, least) log-likelihood lead over the best other candidate name;
# won: strongest ㅝ/ㅟ rival, which both engines settle as the commoner ㅝ.
Evidence = namedtuple("Evidence", "text count printed rival near vowel sure votes latin lead won",
                      defaults=(None, 0.))
# Hangul both engines return for another syllable in worn fax dot print.
WORN = set("을울듯롯되퇴동통당탕듬등붙불")
_VOWELS = {5: 1, 7: 3, 16: 14}
_guard = Lock()
_models = {}


def tidy(text):
    """Drop stray edge marks and repair a misread company bracket."""
    text = re.sub(r"^[;:?!.,'`·|①-⑳㉠-㉻]+|[;:|'`]+$", "", compact(text))
    return re.sub(r"[\[{]([주유재사])\)", r"(\1)", text)


def letters(ch):
    k = ord(ch) - 0xAC00 if len(ch) == 1 else -1
    return (k // 588, k % 588 // 28, k % 28) if 0 <= k < 11172 else None


def _one_letter(a, b):
    a, b = letters(a), letters(b)
    return bool(a and b) and sum(x != y for x, y in zip(a, b)) == 1


def twins(a, b):
    """Equal length and exactly one syllable differing in one letter."""
    odd = [(x, y) for x, y in zip(a, b) if x != y]
    return len(a) == len(b) and len(odd) == 1 and _one_letter(*odd[0])


def _same_vowel(a, b):
    a, b = letters(a), letters(b)
    return bool(a and b) and a != b and a[0] == b[0] and a[2] == b[2] \
        and _VOWELS.get(a[1], a[1]) == _VOWELS.get(b[1], b[1])


def renderings(im):
    import cv2
    wide = [cv2.resize(im, None, fx=f, fy=1, interpolation=cv2.INTER_CUBIC) for f in (1.3, 1.6, 2)]
    pad = max(2, im.shape[0] // 6)
    return [im, *wide, cv2.GaussianBlur(im, (0, 0), max(.6, im.shape[0] / 40)),
            cv2.copyMakeBorder(im, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=(255, 255, 255))]


def _model(kind):
    """(session, characters) or None when the optional Latin model is absent."""
    with _guard:
        if kind not in _models:
            import onnxruntime as ort
            from ocr_worker import isolate_worker
            isolate_worker()
            ort.disable_telemetry_events()
            if kind == "korean":
                from model_setup import checked_paths
                path = checked_paths()[1]
            else:
                import rapidocr
                path = Path(rapidocr.__file__).with_name("models") / "PP-OCRv6_rec_small.onnx"
                if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != LATIN_SHA256:
                    _models[kind] = None
                    return None
            options = ort.SessionOptions()
            options.intra_op_num_threads = 4
            options.inter_op_num_threads = 1
            session = ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
            chars = session.get_modelmeta().custom_metadata_map["character"].split("\n")
            size = session.run(None, {session.get_inputs()[0].name: _tensor(_blank())})[0].shape[-1]
            _models[kind] = session, (["", *chars] + [" "] * size)[:size]
        return _models[kind]


def _blank():
    import numpy as np
    return np.full((48, 320, 3), 255, np.uint8)


def _tensor(im):
    import cv2
    import numpy as np
    w = max(8, math.ceil(48 * im.shape[1] / im.shape[0]))
    out = np.zeros((1, 3, 48, max(320, w)), np.float32)
    out[0, :, :, :w] = (cv2.resize(im, (w, 48)).astype(np.float32) / 127.5 - 1).transpose(2, 0, 1)
    return out


def emissions(kind, images):
    """[(character, probability, {other character: probability})] per image."""
    model = _model(kind)
    if model is None:
        return None
    return [_collapse(f, model[1]) for f in _frames(model[0], images)]


def _frames(session, images):
    name = session.get_inputs()[0].name
    # One image at a time is about three times faster here than a batch.
    return (session.run(None, {name: _tensor(im)})[0][0] for im in images)


def _likelihoods(frames, chars, texts):
    """Best-path log likelihood of every text; spaces must count as blanks."""
    import numpy as np
    index = {c: chars.index(c) for c in set("".join(texts)) if c in chars}
    ids = [[index.get(c) for c in t] for t in texts]
    known = [i for i, k in enumerate(ids) if k and None not in k]
    out = np.full(len(texts), -np.inf)
    if not known:
        return out
    size = 2 * max(len(ids[i]) for i in known) + 1
    labels = np.zeros((len(known), size), int)
    for row, i in enumerate(known):
        labels[row, 1:2 * len(ids[i]):2] = ids[i]
    score = np.log(np.clip(frames[:, labels], 1e-6, 1))
    skip = np.zeros(labels.shape, bool)
    skip[:, 3::2] = labels[:, 3::2] != labels[:, 1:-2:2]
    best = np.full(labels.shape, -1e9)
    best[:, :2] = score[0][:, :2]
    for t in range(1, len(score)):
        move = best.copy()
        move[:, 1:] = np.maximum(move[:, 1:], best[:, :-1])
        move[:, 2:] = np.where(skip[:, 2:], np.maximum(move[:, 2:], best[:, :-2]), move[:, 2:])
        best = move + score[t]
    for row, i in enumerate(known):
        end = 2 * len(ids[i])
        out[i] = best[row, end - 1:end + 1].max()
    return out


def _lead(frames, chars, text, others):
    """How far text leads every other candidate, over the renderings' frames."""
    import numpy as np
    rivals = Counter()
    for f in frames:
        best = f.argmax(1)
        for t in np.nonzero(best)[0]:
            for k in np.argpartition(f[t], -4)[-4:]:
                if k and k != best[t] and f[t, k] > .02:
                    pair = chars[best[t]], chars[k]
                    rivals[pair] = max(rivals[pair], float(f[t, k]))
    pool = set(others)
    for (a, b), _ in rivals.most_common(8):
        if b.strip():
            pool |= {text[:i] + b + text[i + 1:] for i, ch in enumerate(text) if ch == a}
    pool = [v for v in pool - {text, ""} if len(v) < 60]
    if not pool or not text:
        return None
    gaps, spaces = [], [i for i, c in enumerate(chars) if c == " "]
    for f in frames:
        f = f.copy()
        f[:, 0] += f[:, spaces].sum(1)
        found = _likelihoods(f, chars, [text, *pool])
        gaps.append(float(found[0] - found[1:].max()))
    return float(np.median(gaps)), min(gaps)


def _collapse(frames, chars):
    import numpy as np
    best, out, i = frames.argmax(1), [], 0
    while i < len(best):
        j = i
        while j < len(best) and best[j] == best[i]:
            j += 1
        if best[i]:
            other = frames[max(0, i - 1):j + 1].max(0)
            other[[0, best[i]]] = 0
            out.append((chars[best[i]], float(frames[i:j, best[i]].max()),
                        {chars[k]: float(other[k]) for k in np.argpartition(other, -4)[-4:] if other[k] > 1e-5}))
        i = j
    return out


def summarise(reads, latin=None):
    """Evidence from the six renderings' emissions of one name."""
    texts = ["".join(c for c, _, _ in e) for e in reads]
    votes = Counter(tidy(t) for t in texts)
    text, count = votes.most_common(1)[0]
    rival, near, vowel, low, won = [], [], [], [], 0.
    for e in reads:
        r = n = v = 0.
        for i, (ch, _, others) in enumerate(e):
            if ch == " ":
                continue
            beside = {e[k][0] for k in (i - 1, i + 1) if 0 <= k < len(e)}
            for other, p in others.items():
                if other == " " or other in beside:
                    continue
                r = max(r, p)
                n = max(n, p if _one_letter(ch, other) else 0.)
                if _same_vowel(ch, other):
                    v = max(v, p)
                    won = max(won, p if {letters(ch)[1], letters(other)[1]} == {14, 16} else 0.)
        rival.append(r)
        near.append(n)
        vowel.append(v)
        low.append(min([p for ch, p, _ in e if ch != " "], default=0.))
    printed = re.sub(r"^[①-⑳㉠-㉻\s]+", "", next(t for t in texts if tidy(t) == text)).strip()
    if compact(printed) != text:
        printed = text
    return Evidence(text, count, printed, max(rival), sorted(near)[len(near) // 2], max(vowel),
                    sorted(low)[len(low) // 3], votes, latin, None, won)


def read_names(cells, windows=None):
    """Evidence for every list of text-line images, None for an empty cell.

    windows: the other engine's readings per cell, rivals of the first reading.
    """
    import cv2
    import numpy as np
    first = []
    for i, images in enumerate(cells):
        if not images:
            first.append(None)
            continue
        session, chars = _model("korean")
        views = [renderings(im) for im in images]
        frames = [list(_frames(session, [v[k] for v in views])) for k in range(RENDERINGS)]
        e = summarise([sum((_collapse(f, chars) for f in lines), []) for lines in frames])
        others = {tidy(v) for v in (windows[i] if windows else ())} | set(e.votes)
        first.append(e._replace(lead=_lead([np.concatenate(v) for v in frames], chars, e.text, others)))
    foreign = [i for i, e in enumerate(first) if e and e.text and e.text.isascii()]
    jobs = [im if f == 1 else cv2.resize(im, None, fx=f, fy=1, interpolation=cv2.INTER_CUBIC)
            for i in foreign for f in (1, 1.5) for im in cells[i]]
    found = emissions("latin", jobs) if jobs else None
    at = 0
    for i in foreign:
        if found is None:
            break
        pair = []
        for _ in (1, 1.5):
            pair.append("".join(c for e in found[at:at + len(cells[i])] for c, _, _ in e).strip())
            at += len(cells[i])
        first[i] = first[i]._replace(latin=tuple(pair))
    return first


def ambiguous(text):
    """A code mixing letters and digits gives no hint whether I is 1 or O is 0."""
    return any(len(w) > 7 and re.search(r"[I1l]", w) and len(re.findall(r"\d", w)) > 1 and re.search(r"[A-Z]", w)
               for w in re.split(r"[^0-9A-Za-z]+", text))


def _balanced(text):
    # Printed names are cut at a fixed width, so only an open tail may miss ")".
    text = re.sub(r"^(?=[주유재사]\))", "(", text)
    if text.count(")") > text.count("(") or re.match(r"[^\w(*]", text) or re.search(r"[,\-]$", text):
        return False
    return text.count("(") == text.count(")") or bool(re.search(r"\([^)]*$", text))


def _extra(short, long):
    """Positions in long of the characters it has beyond short, None if not so."""
    at, i = [], 0
    for k, ch in enumerate(long):
        if i < len(short) and ch == short[i]:
            i += 1
        else:
            at.append(k)
    return at if i == len(short) and at else None


def _folded(text):
    return re.sub(r"[J()\[\]Il1|]", "|", compact(text)).translate(str.maketrans("SOQ", "500"))


def _leading(c, e, seen, steady):
    """The name when it clearly outruns every other reading of its own image.

    steady: most names of the file read alike; a bad fax misleads both engines.
    """
    if not steady or c["twin"] or not e.lead or e.won >= .05 or c["worn"] and WORN & set(e.text):
        return None
    longer = [v for v in seen | set(e.votes) if any(v[k].isalnum() for k in _extra(e.text, v) or ())]
    if longer:
        # One engine drops a lone capital between syllables: 이디야M포인트.
        for v in longer:
            at = _extra(e.text, v)
            if v in seen and e.count >= 3 and len(at) == 1 and 0 < at[0] < len(v) - 1 \
                    and re.fullmatch("[A-HJ-NP-Z]", v[at[0]]) and letters(v[at[0] - 1]) and letters(v[at[0] + 1]):
                return v if _balanced(v) else None
        return None
    if not _balanced(e.text) or re.search(r"[_\-]$", e.text):
        return None
    median, least = e.lead
    if e.text in seen:
        return e.printed if e.count >= 3 and median >= 1 else None
    if e.count < RENDERINGS or any(_extra(v, e.text) for v in seen if v):
        return None
    close = max([SequenceMatcher(None, e.text, v).ratio() for v in seen], default=0)
    return e.printed if median >= 3 and least >= 2 and close >= .6 else None


def judge(cells):
    """Settle 'merchant' cells of one file from cell['names'] and the two reads."""
    known = [c for c in cells if c.get("names") and c["names"].text]
    support = Counter(c["names"].text for c in known if c["names"].count >= 3)
    # A name seen far more often than its twin is not put in doubt by it.
    doubted = {a for a in support if any(twins(a, b) and support[b] * 5 > support[a] for b in support)}
    firm = Counter(c["names"].text for c in known if c["names"].count >= RENDERINGS - 1)
    strong, steady_file = set(), sum(c["names"].count >= RENDERINGS - 1 for c in known) * 2 > len(known)
    for c in known:
        e = c["names"]
        c["twin"] = e.text in doubted
        seen = {tidy(v) for v in c["windows"]} - {""}
        if e.text.isascii():
            # Steady in one model and repeated by the other, in either direction.
            reads = {compact(v): v for v in e.latin or () if compact(v)}
            steady = [k for k in reads if len(reads) == 1 and (k in {compact(v) for v in e.votes} or k in seen)
                      or k == e.text and e.count == RENDERINGS]
            if not steady and len(reads) == 1:
                # The models differ only in hooks and bars such as J and ].
                steady = [k for k in reads if _folded(k) in {_folded(v) for v in e.votes}]
            c["sure"] = len(steady) == 1 and not ambiguous(steady[0])
            if steady:
                c["name"] = reads[steady[0]]
            continue
        c["fit"] = not c["twin"] and _balanced(e.text) and not (c["worn"] and WORN & set(e.text))
        before = c["ok"] and tidy(c["value"]) == e.text and e.count >= 3
        both = e.text in seen and e.count >= 4
        alone = not c["worn"] and e.count == RENDERINGS and e.rival < .1 \
            and max([SequenceMatcher(None, e.text, v).ratio() for v in seen], default=0) >= .5
        c["name"] = e.printed
        c["sure"] = c["fit"] and (before or both or alone) and e.near < .15 \
            and e.vowel < (.15 if firm[e.text] >= 4 else .05) and e.sure >= (.5 if c["worn"] else .4)
        if c["sure"] and e.near < .06:
            strong.add(e.text)
        if not c["sure"]:
            name = _leading(c, e, seen, steady_file)
            if name:
                c.update(sure=True, name=name)
    for c in cells:
        e = c.get("names")
        sure = c.get("sure", False)
        if e and not sure and c.get("fit") and e.text in strong and e.count >= (4 if c["worn"] else 3):
            sure = True
        if sure:
            c.update(ok=True, value=compact(c["name"]), text=c["name"])
        else:
            c["ok"] = False
