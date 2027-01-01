"""Read-only extraction of CardOCR financial cells with explicit source-row mapping."""
import argparse
import hashlib
import io
import json
import re
from pathlib import Path
from issuer_evaluation_gate import key, valid_money

NORMAL = "거래내역"
REVIEW = "검토필요_거래내역"
HEADER = {"L1": "당월 결제원금", "M1": "당월 수수료", "N1": "당월 결제금액"}
COLS = {"principal": "L", "fee": "M", "billed": "N"}
COLS_V2 = COLS | {"original_amount": "F"}
HEADER_V2 = HEADER | {"F1": "이용금액"}
ISSUER_LABELS = {"NH": "농협", "SHINHAN": "신한", "HYUNDAI": "현대", "SAMSUNG": "삼성"}



def review_flags(sheet, last_row, columns=COLS):
    """Read the writer's issue list; an explicit flag overrides a populated cell."""
    if sheet["B5"].value != "Excel 위치" or sheet["D5"].value != "미확정 항목":
        raise ValueError("unsupported review issue header")
    flagged = set()
    # The writer's transaction columns are A:U. Unknown locations are not
    # ignorable, even when they do not happen to name a monetary column.
    cell_ref = re.compile(re.escape(REVIEW) + r"!([A-U])([1-9][0-9]*)")
    row_ref = re.compile(re.escape(REVIEW) + r" ([1-9][0-9]*)행")
    summary_header = ("원문 검산 항목", "인쇄값 판독 후보", "확정합(부분합)",
                      "차액(인쇄−확정합)", "미확정 개수", "검산 범위 행수", "상태")
    summary_seen = False
    for cells in sheet.iter_rows(min_row=6, max_col=7, values_only=True):
        if all(v is None or v == "" for v in cells):
            continue  # tolerate inserted blank lines without losing later flags
        kind, location = cells[0], cells[1]
        if cells == summary_header:
            if summary_seen:
                raise ValueError("duplicate review summary header")
            summary_seen = True
            continue
        if summary_seen:
            # The writer emits a text scope name, optional integer amounts /
            # counts in B:F, and a textual status in G. Reject malformed issue
            # rows even after the summary header, rather than silently hiding
            # a misspelled kind or a bare Excel reference such as L2.
            if (not isinstance(kind, str) or not kind.strip()
                or kind.strip() in ("거래", "별도조정", "문서 검토")
                or kind != kind.strip() or kind.startswith("=")
                or any(v is not None and not valid_money(v) for v in cells[1:6])
                or any(v is not None and v < 0 for v in cells[4:6])
                or not isinstance(cells[6], str) or not cells[6].strip()
                or cells[6].startswith("=")):
                raise ValueError("malformed review summary row")
            continue
        if kind == "문서 검토":
            if location is not None:
                raise ValueError("document review unexpectedly references a cell")
            continue
        if kind != "거래":
            raise ValueError("unknown review issue kind")
        if not isinstance(location, str):
            raise ValueError("transaction review issue lacks a valid Excel location")
        match = cell_ref.fullmatch(location)
        if match:
            col, row = match.group(1), int(match.group(2))
            if not 2 <= row <= last_row:
                raise ValueError("review location outside transaction rows")
            if col in columns.values():
                flagged.add((row, col))
        else:
            match = row_ref.fullmatch(location)
            if not match:
                raise ValueError("ambiguous review location")
            row = int(match.group(1))
            if not 2 <= row <= last_row:
                raise ValueError("review row outside transaction rows")
            # A row-only location cannot establish which amount is approved.
            flagged.update((row, col) for col in columns.values())
    if not summary_seen:
        raise ValueError("review issue section has no recognized summary boundary")
    return flagged


def extract(workbook_bytes, mapping, schema=1):
    from openpyxl import load_workbook
    if type(schema) is not int or schema not in (1, 2):
        raise ValueError("unsupported evaluation schema")
    headers, columns = (HEADER_V2, COLS_V2) if schema == 2 else (HEADER, COLS)
    if mapping.get("schema") != 1 or mapping.get("workbook_sha256") != hashlib.sha256(workbook_bytes).hexdigest():
        raise ValueError("workbook hash or mapping schema mismatch")
    if mapping.get("kind") != "independent_source_row_mapping":
        raise ValueError("independent source mapping required")
    w = load_workbook(io.BytesIO(workbook_bytes), read_only=True, data_only=False)
    try:
        names = set(w.sheetnames)
        if names == {NORMAL}:
            sheet_name = NORMAL
        elif names == {REVIEW, "검토필요"}:
            sheet_name = REVIEW
        else:
            raise ValueError("unsupported/ambiguous workbook schema (including adjustment sheets)")
        s = w[sheet_name]
        if s["A1"].value != "카드사" or any(s[c].value != h for c,h in headers.items()):
            raise ValueError("unexpected transaction columns")
        source = {}
        physical = set()
        for row in mapping["rows"]:
            k = key(row)
            n = row.get("excel_row")
            if row.get("sheet") != sheet_name or type(n) is not int or n < 2 or n in source:
                raise ValueError("ambiguous Excel row mapping")
            if k in physical:
                raise ValueError("duplicate physical source row mapping")
            source[n] = row
            physical.add(k)
        if set(source) != set(range(2, s.max_row + 1)):
            raise ValueError("mapping does not cover all Excel transaction rows")
        flagged = review_flags(w["검토필요"], s.max_row, columns) if sheet_name == REVIEW else set()
        result = []
        for n, cells in enumerate(s.iter_rows(min_row=2, max_col=21), 2):
            row = source[n]
            if cells[0].value != ISSUER_LABELS[row["issuer"]]:
                raise ValueError("issuer mismatch")
            fields = {}
            for name, col in columns.items():
                cell = cells[ord(col)-65]
                if cell.value is None:
                    # The normal writer does not distinguish source blank and missing.
                    fields[name] = {"status": "review"}
                elif cell.data_type != "n" or not valid_money(cell.value):
                    raise ValueError("unexpected non-integer/formula monetary cell")
                elif (n, col) in flagged:
                    fields[name] = {"status": "review"}
                else:
                    fields[name] = {"status": "approved", "value": cell.value}
            result.append({k: row[k] for k in ("issuer", "document", "page", "physical_row")} | {"fields":fields})
        return result
    finally:
        w.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("xlsx", type=Path)
    p.add_argument("mapping", type=Path)
    p.add_argument("truth_manifest", type=Path)
    args = p.parse_args()
    try:
        m = json.loads(args.truth_manifest.read_text(encoding="utf-8-sig"))
        if "candidate" in m or "truth" not in m or m.get("schema") not in (1, 2):
            raise ValueError("source truth manifest only required")
        m["candidate"] = extract(args.xlsx.read_bytes(), json.loads(args.mapping.read_text(encoding="utf-8-sig")), m["schema"])
    except (ValueError, KeyError, TypeError, OSError) as e:
        p.exit(2, str(e)+"\n")
    print(json.dumps(m, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
