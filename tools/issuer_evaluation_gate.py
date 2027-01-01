"""Offline evaluation of independently annotated physical rows, never OCR confidence.

Input is a locally prepared JSON manifest; see docs/ISSUER_EVALUATION_GATE.md.
No document or workbook is read or transmitted by this utility.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from pathlib import Path

ISSUERS = ("NH", "SHINHAN", "HYUNDAI", "SAMSUNG")
FIELDS = ("principal", "fee", "billed")
FIELDS_V2 = FIELDS + ("original_amount",)
TARGET = 0.96


def key(row):
    doc, page, physical = (row.get(k) for k in ("document", "page", "physical_row"))
    if not isinstance(doc, str) or not re.fullmatch(r"[0-9a-f]{64}", doc):
        raise ValueError("document must be a lowercase SHA-256")
    if type(page) is not int or type(physical) is not int or page < 1 or physical < 1:
        raise ValueError("page and physical_row must be positive integers")
    if row.get("issuer") not in ISSUERS:
        raise ValueError("unknown issuer")
    return row["issuer"], doc, page, physical


def valid_money(v):
    return type(v) is int  # whole KRW; bool and floating-point are not amounts


def evaluate(manifest, selected=None):
    schema = manifest.get("schema")
    if type(schema) is not int or schema not in (1, 2):
        raise ValueError("unsupported schema")
    financial_fields = FIELDS_V2 if schema == 2 else FIELDS
    selected = tuple(selected or ISSUERS)
    if len(set(selected)) != len(selected) or any(i not in ISSUERS for i in selected):
        raise ValueError("invalid issuer selection")
    docs = manifest.get("documents", {})
    if not isinstance(docs, dict):
        raise ValueError("documents must be an expected source inventory")
    for doc_sha, spec in docs.items():
        if (not re.fullmatch(r"[0-9a-f]{64}", doc_sha) or not isinstance(spec, dict)
            or spec.get("issuer") not in ISSUERS or spec.get("kind") != "source_visual"):
            raise ValueError("invalid expected source document")
    truth, predictions = {}, collections.defaultdict(list)
    for row in manifest["truth"]:
        k = key(row)
        doc = docs.get(k[1], {})
        if doc.get("issuer") != k[0] or doc.get("kind") != "source_visual":
            raise ValueError("truth must reference independently annotated source_visual document")
        if k in truth:
            raise ValueError("duplicate truth physical row")
        fields = row.get("fields", {})
        if not isinstance(fields, dict) or set(fields) != set(financial_fields):
            raise ValueError("truth requires exactly the schema's financial fields")
        for f, spec in fields.items():
            states = ("value", "blank", "unknown", "derived") if schema == 2 and f == "original_amount" else ("value", "blank", "unknown")
            if not isinstance(spec, dict) or spec.get("state") not in states:
                raise ValueError("invalid truth state")
            if spec["state"] == "value" and not valid_money(spec.get("value")):
                raise ValueError("truth money must be integer KRW")
        truth[k] = fields
    for row in manifest["candidate"]:
        k = key(row)
        fields = row.get("fields", {})
        if not isinstance(fields, dict) or set(fields) - set(financial_fields):
            raise ValueError("invalid candidate fields")
        for spec in fields.values():
            if not isinstance(spec, dict) or spec.get("status") not in ("approved", "review"):
                raise ValueError("invalid candidate status")
            if spec["status"] == "approved" and "value" not in spec:
                raise ValueError("approved field must explicitly carry value (or null)")
        predictions[k].append(fields)

    result = {}
    for issuer in selected:
        keys = {k for k in truth if k[0] == issuer}
        expected_documents = {sha for sha, spec in docs.items() if spec["issuer"] == issuer}
        missing_documents = expected_documents - {k[1] for k in keys}
        if not keys:
            result[issuer] = {"pass": False, "reason": "no independently annotated rows",
                              "missing_truth_documents": len(missing_documents)}
            continue
        counts = collections.Counter()
        counts["missing_truth_documents"] = len(missing_documents)
        fields = {f: collections.Counter() for f in financial_fields}
        for k in sorted(keys):
            candidates = predictions.get(k, [])
            if not candidates:
                counts["missing_rows"] += 1
            elif len(candidates) > 1:
                counts["duplicate_rows"] += 1  # physical keys, not number of copies
                counts["extra_copies"] += len(candidates) - 1
            row_ok = len(candidates) == 1
            for f in financial_fields:
                truth_spec = truth[k][f]
                state = truth_spec["state"]
                c = fields[f]
                c["source_" + state] += 1
                for candidate in candidates:
                    pred = candidate.get(f, {})
                    if pred.get("status") != "approved":
                        continue
                    v = pred["value"]
                    correct = (state == "blank" and v is None) or (
                        state == "value" and valid_money(v) and v == truth_spec["value"]
                    )
                    if not correct:
                        counts["unsafe_approved_cells"] += 1
                        c["unsafe_approved"] += 1
                pred = candidates[0].get(f, {}) if len(candidates) == 1 else {}
                approved = pred.get("status") == "approved"
                correct = approved and (
                    (state == "blank" and pred.get("value") is None)
                    or (state == "value" and valid_money(pred.get("value"))
                        and pred["value"] == truth_spec["value"])
                )
                if correct:
                    c["correct"] += 1
                    c["correct_" + state] += 1
                elif state not in ("unknown", "derived"):
                    c["not_correct"] += 1
                if not approved:
                    c["review_or_missing"] += 1
                if not correct:
                    row_ok = False
            if row_ok:
                counts["complete_correct_rows"] += 1
        for k, copies in predictions.items():
            if k[0] == issuer and k not in keys:
                counts["unexpected_rows"] += 1
                counts["unexpected_copies"] += len(copies)
                counts["unsafe_approved_cells"] += sum(
                    s.get("status") == "approved" for row in copies for s in row.values()
                )
        n = len(keys)
        field_out = {}
        for f, c in fields.items():
            # Unknowns and derived values remain in the denominator: no unverifiable approval earns credit.
            value_denominator = n - c["source_blank"]
            field_out[f] = {**dict(c), "denominator": n, "accuracy": c["correct"] / n,
                            "value_denominator": value_denominator,
                            "value_accuracy": (c["correct_value"] / value_denominator
                                               if value_denominator else None)}
        row_accuracy = counts["complete_correct_rows"] / n
        passed = (row_accuracy >= TARGET and all(v["accuracy"] >= TARGET and
                  v["value_accuracy"] is not None and v["value_accuracy"] >= TARGET
                  for v in field_out.values())
                  and not any(counts[x] for x in ("missing_rows", "duplicate_rows", "unexpected_rows",
                                                   "missing_truth_documents", "unsafe_approved_cells")))
        result[issuer] = {**dict(counts), "source_rows": n, "row_accuracy": row_accuracy,
                          "fields": field_out, "pass": passed}
    return {"target": TARGET, "schema": schema, "includes_printed_usage": schema == 2,
            "scope": list(selected), "all_four_issuers": set(selected) == set(ISSUERS),
            "pass": all(r["pass"] for r in result.values()), "issuers": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--issuer", choices=ISSUERS, action="append")
    args = parser.parse_args()
    try:
        report = evaluate(json.loads(args.manifest.read_text(encoding="utf-8-sig")), args.issuer)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print("Invalid evaluation input: " + str(exc), file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
