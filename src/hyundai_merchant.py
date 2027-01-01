"""Clear a Hyundai compact merchant only on cross-engine agreement.

Two RapidOCR reads (page and crop) share the same systematic Hangul errors, so
their agreement is never evidence. The value must equal the separate Windows
Korean OCR read of the same physical source row, ignoring whitespace only.
Anything else, including Windows OCR being unavailable, keeps the blank.
"""
from __future__ import annotations
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

_DPIS = (300, 600)


def compact(text):
    return "".join(text.split()) if isinstance(text, str) else ""


def agreed(reads, windows):
    """Return the single RapidOCR read that Windows OCR repeats exactly."""
    seen = {compact(v) for v in windows} - {""}
    hits = {}
    for text in reads:
        if compact(text) in seen:
            hits.setdefault(compact(text), " ".join(text.split()))
    return next(iter(hits.values())) if len(hits) == 1 else None


def lane_text(words, left, right):
    inside = [w for w in words if left < w["x"] + w["w"] / 2 < right]
    return "".join(w["text"] for w in sorted(inside, key=lambda w: w["x"]))


def uncovered_ink(row, left, right, words):
    """True if printed marks in the lane extend beyond the words read there.

    Both engines can omit the same detached word; agreement cannot see that.
    """
    inside = [w for w in words if left < w["x"] + w["w"] / 2 < right]
    if not inside:
        return True
    height = max(w["h"] for w in inside)
    top = max(0, int(min(w["y"] for w in inside)))
    bottom = int(max(w["y"] + w["h"] for w in inside)) + 1
    dark = (row[top:bottom] < 128).sum(axis=0)
    lo = min(w["x"] for w in inside) - height / 2
    hi = max(w["x"] + w["w"] for w in inside) + height / 2
    outside = dark[round(left):max(round(left), int(lo))].sum() + dark[int(hi):round(right)].sum()
    return bool(outside > height * height * .05)


def read_windows(images):
    """Read named grayscale rows with the installed Korean Windows OCR."""
    from ocr_worker import _windows_local_mode
    if sys.platform != "win32" or not _windows_local_mode.get() or not images:
        return {}
    import cv2
    script = Path(__file__).with_name("windows_ocr_ko.ps1")
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    folder, rows = images
    with tempfile.TemporaryDirectory(prefix="merchant_", dir=folder) as tmp:
        cells = Path(tmp) / "cells"
        cells.mkdir()
        for name, im in rows.items():
            ok, data = cv2.imencode(".png", im)
            if not ok:
                return {}
            (cells / name).write_bytes(data.tobytes())
        out = Path(tmp) / "result.json"
        # The machine's script policy is respected, never bypassed.
        done = subprocess.run(
            [str(shell), "-NoProfile", "-NonInteractive", "-File", str(script),
             "-InputDir", str(cells), "-OutputFile", str(out)],
            capture_output=True, timeout=120,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if done.returncode or not out.is_file():
            return {}
        found = json.loads(out.read_text(encoding="utf-8-sig"))
    return {v["file"]: v["words"] for v in found if v.get("ok") and v["file"] in rows}


def _render(source, page):
    import numpy as np
    import pypdfium2 as pdfium
    with pdfium.PdfDocument(source) as pdf:
        pdf_page = pdf[page - 1]
        try:
            pw, ph = pdf_page.get_size()
            if pw <= 0 or ph <= 0 or pw * ph * (max(_DPIS) / 72) ** 2 > 100_000_000:
                return None
            images = {}
            for dpi in _DPIS:
                bitmap = pdf_page.render(scale=dpi / 72, grayscale=True)
                try:
                    im = np.asarray(bitmap.to_numpy()).copy()
                finally:
                    bitmap.close()
                images[dpi] = im[:, :, 0] if im.ndim == 3 else im
            return images
        finally:
            pdf_page.close()


def windows_rows(doc, pg, header, rows):
    """Read each physical row once with Windows OCR for every optional check.

    Returns {row index: {dpi: (strip, words)}}, or {} when unavailable.
    """
    from statistics import median
    from card_table import page_tokens
    from hyundai_compact_money import lanes, row_window, summary_rows
    from ocr_worker import _windows_local_mode
    if sys.platform != "win32" or not _windows_local_mode.get():
        return {}
    page, cols = pg.get("page"), lanes(header)
    source = doc.get("_source_pdf_bytes") or doc.get("_source_pdf")
    if not source or not cols or not pg.get("image_path"):
        return {}
    ids = [r.get("physical_row_id") for r in rows]
    if (any(not isinstance(v, str) or not v.startswith(f"{page}:compact:") for v in ids)
            or len(set(ids)) != len(ids)):
        return {}
    images = _render(source, page)
    if images is None:
        return {}
    ys = [r["source_y"] for r in rows]
    marks = summary_rows(page_tokens(pg), cols, median(z["y"] for z in header.values()), 1)
    strips = {}
    for i, y in enumerate(ys):
        cut = {}
        for dpi, im in images.items():
            bounds = row_window(y, ys + marks, im.shape[0])
            if bounds and bounds[0] < bounds[1]:
                cut[f"{i:04}_{dpi}.png"] = im[bounds[0]:bounds[1]]
        if len(cut) == len(images):
            strips.update(cut)
    words = read_windows((str(Path(pg["image_path"]).parent), strips))
    found = {}
    for name, strip in strips.items():
        if name in words:
            i, dpi = name[:-4].split("_")
            found.setdefault(int(i), {})[int(dpi)] = (strip, words[name])
    return found


def attach(header, rows, reader, evidence):
    import cv2
    from hyundai_compact_money import _DIAGNOSTIC, _read_crops, lanes
    cols = lanes(header)
    if not cols:
        return
    lo, hi = cols["merchant"]
    pending, crops = [], []
    for i, views in sorted(evidence.items()):
        fine = views.get(max(_DPIS))
        if fine is None or rows[i]["field_issues"].get("merchant") != [_DIAGNOSTIC]:
            continue
        width = fine[0].shape[1]
        crops.append(cv2.cvtColor(fine[0][:, round(lo * width):round(hi * width)],
                                  cv2.COLOR_GRAY2BGR))
        pending.append(i)
    if not pending:
        return
    accepted = {}
    for i, (crop, _) in zip(pending, _read_crops(crops, reader)):
        seen = []
        for strip, words in evidence[i].values():
            left, right = lo * strip.shape[1], hi * strip.shape[1]
            if not uncovered_ink(strip, left, right, words):
                seen.append(lane_text(words, left, right))
        value = agreed((rows[i].get("merchant"), crop), seen)
        if value:
            accepted[i] = value
    for i, value in accepted.items():
        rows[i]["merchant"] = value
        del rows[i]["field_issues"]["merchant"]
        confirmed = rows[i].setdefault("confirmed_fields", [])
        if "merchant" not in confirmed:
            confirmed.append("merchant")
