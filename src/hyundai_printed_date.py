"""Review-only Hyundai compact MM/DD evidence from the original PDF pixels.

A second, full-lane source crop must agree with the uniquely bound printed
OCR token. Agreement is not proof of a year and never approves a date.
"""
from __future__ import annotations

def attach(doc, pg, header, rows, reader):
    from hyundai_compact import _printed_mmdd_candidate
    from hyundai_compact_money import lanes, row_window, _read_crops
    from card_table import page_tokens
    if not rows or not pg.get("image_path"):
        return
    page = pg.get("page")
    source = doc.get("_source_pdf_bytes") or doc.get("_source_pdf")
    if not source or type(page) is not int or page < 1:
        return
    if not isinstance(source, (bytes, str)):
        return
    cols = lanes(header)
    if not cols:
        return
    ys = [r.get("source_y") for r in rows]
    if any(type(y) not in (int, float) for y in ys) or len(set(ys)) != len(ys):
        return
    ids = [r.get("physical_row_id") for r in rows]
    if (any(not isinstance(v, str) or not v.startswith(f"{page}:compact:") for v in ids)
            or len(set(ids)) != len(ids)):
        return
    tokens = page_tokens(pg)
    lane = cols["date"]
    pending, crops = [], []
    import cv2
    import numpy as np
    import pypdfium2 as pdfium
    with pdfium.PdfDocument(source) as pdf:
        if page > len(pdf):
            return
        pdf_page = pdf[page - 1]
        try:
            # Bound optional reread memory. A long/oversize page stays in
            # review rather than being cropped or silently downscaled.
            pw, ph = pdf_page.get_size()
            if pw <= 0 or ph <= 0 or pw * ph * (600 / 72) ** 2 > 100_000_000:
                return
            bitmap = pdf_page.render(scale=600 / 72, grayscale=True)
            try:
                im = np.asarray(bitmap.to_numpy()).copy()
            finally:
                bitmap.close()
        finally:
            pdf_page.close()
    if im.ndim == 3:
        im = im[:, :, 0]
    if im.ndim != 2:
        return
    h, w = im.shape
    left, right = (round(v * w) for v in lane)
    if not 0 <= left < right <= w:
        return
    for i, r in enumerate(rows):
        # Do not replace complete dates, user-attested dates or policy dates.
        # Physical IDs are assigned only after the compact inventory check.
        if (not str(r.get("physical_row_id") or "").startswith(f"{page}:compact:")
                or r.get("date_source") is not None
                or not r.get("field_issues", {}).get("date")
                or not isinstance(r.get("date"), str) or len(r["date"]) != 5):
            continue
        y = ys[i]
        bounds = row_window(y, ys, h)
        if bounds is None:
            continue
        top, bottom = bounds
        owners = [t for t in tokens if lane[0] <= t["x"] < lane[1]
                  and top <= t["y"] * h < bottom
                  and _printed_mmdd_candidate(t["t"])]
        if len(owners) != 1:
            continue
        owner = owners[0]
        candidate = _printed_mmdd_candidate(owner["t"]).replace(".", "/").replace("-", "/")
        if not .85 <= owner["s"] <= 1 or r["date"] != candidate.replace("/", "-"):
            continue
        crop = im[top:bottom, left:right]
        if not crop.size:
            continue
        crops.append(cv2.cvtColor(crop, cv2.COLOR_GRAY2BGR))
        pending.append((i, candidate))
    for (i, candidate), (raw, score) in zip(pending, _read_crops(crops, reader)):
        other = _printed_mmdd_candidate(raw)
        if (other and other.replace(".", "/").replace("-", "/") == candidate
                and .90 <= score <= 1):
            rows[i]["printed_month_day"] = candidate
            rows[i]["field_issues"]["date"].append(
                "원문 월일 대조 후보만 표시: 연도 미확정, 검토 필요"
            )
