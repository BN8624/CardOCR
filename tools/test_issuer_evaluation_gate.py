import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from issuer_evaluation_gate import evaluate, FIELDS, ISSUERS

DOCS = {issuer: str(i + 1) * 64 for i, issuer in enumerate(ISSUERS)}


def sample(n=25):
    documents = {DOCS[i]: {"issuer": i, "kind": "source_visual"} for i in ISSUERS}
    truth, candidate = [], []
    for issuer in ISSUERS:
        for index in range(1, n + 1):
            key = {"issuer": issuer, "document": DOCS[issuer], "page": 1, "physical_row": index}
            values = {"principal": 1000 + index, "fee": 0, "billed": 1000 + index}
            truth.append({**key, "fields": {f: {"state": "value", "value": v} for f, v in values.items()}})
            candidate.append({**key, "fields": {f: {"status": "approved", "value": v} for f, v in values.items()}})
    return {"schema": 1, "documents": documents, "truth": truth, "candidate": candidate}


def sample_v2(n=25):
    d=sample(n)
    d["schema"]=2
    for r in d["truth"]:
        r["fields"]["original_amount"]={"state":"value","value":-1000-r["physical_row"]}
    for r in d["candidate"]:
        r["fields"]["original_amount"]={"status":"approved","value":-1000-r["physical_row"]}
    return d


def with_inventory(d):
    d["physical_inventory"] = {
        sha: {"kind": "independent_source_visual_inventory", "page_count": 2,
              "pages": [{"page": 1, "physical_rows": [r["physical_row"] for r in d["truth"]
                                                      if r["document"] == sha]},
                        {"page": 2, "physical_rows": []}]}
        for sha in d["documents"]
    }
    return d


class GateTests(unittest.TestCase):
    def test_independent_inventory_full_and_scoped(self):
        d = with_inventory(sample_v2())
        self.assertTrue(evaluate(d)["all_four_financial_inventory_pass"])
        self.assertFalse(evaluate(sample_v2())["all_four_financial_inventory_pass"])
        legacy = evaluate(with_inventory(sample()))
        self.assertTrue(legacy["pass"])
        self.assertFalse(legacy["all_four_financial_inventory_pass"])
        r = evaluate(d, ["NH"])
        self.assertTrue(r["pass"])
        self.assertFalse(r["all_four_financial_inventory_pass"])

    def test_shared_truth_candidate_omission_uses_inventory_denominator(self):
        d = with_inventory(sample_v2(100))
        d["truth"].pop(0)
        d["candidate"].pop(0)
        r = evaluate(d)
        self.assertFalse(r["all_four_financial_inventory_pass"])
        nh = r["issuers"]["NH"]
        self.assertEqual(nh["missing_truth_rows"], 1)
        self.assertEqual(nh["missing_rows"], 1)
        self.assertEqual(nh["source_rows"], 100)
        self.assertEqual(nh["row_accuracy"], .99)
        self.assertEqual(nh["fields"]["principal"]["denominator"], 100)
        self.assertTrue(evaluate(d, ["SHINHAN"])["pass"])

    def test_shared_invented_row_not_in_inventory(self):
        d = with_inventory(sample_v2())
        d["truth"][0]["physical_row"] = 500
        d["candidate"][0]["physical_row"] = 500
        r = evaluate(d)["issuers"]["NH"]
        self.assertEqual(r["unexpected_truth_rows"], 1)
        self.assertEqual(r["unexpected_rows"], 1)
        self.assertEqual(r["missing_truth_rows"], 1)
        self.assertFalse(r["pass"])

    def test_inventory_requires_empty_pages_and_unique_keys(self):
        for edit in ("page_missing", "duplicate_page", "duplicate_row", "missing_doc", "bad_kind"):
            d = with_inventory(sample())
            spec = d["physical_inventory"][DOCS["NH"]]
            if edit == "page_missing":
                spec["pages"].pop()
            elif edit == "duplicate_page":
                spec["pages"].append(copy.deepcopy(spec["pages"][0]))
            elif edit == "duplicate_row":
                spec["pages"][0]["physical_rows"].append(1)
            elif edit == "missing_doc":
                del d["physical_inventory"][DOCS["NH"]]
            else:
                spec["kind"] = "ocr_output"
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                evaluate(d)

    def test_full_inventory_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.json"
            cmd = [sys.executable, str(Path(__file__).with_name("issuer_evaluation_gate.py")),
                   str(path), "--require-full-inventory"]
            path.write_text(json.dumps(sample()), encoding="utf-8")
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 1)
            path.write_text(json.dumps(with_inventory(sample())), encoding="utf-8")
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 1)
            path.write_text(json.dumps(with_inventory(sample_v2())), encoding="utf-8")
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertEqual(subprocess.run(cmd + ["--issuer", "NH"], capture_output=True).returncode, 1)


    def test_v2_printed_usage_signed_and_legacy_scope(self):
        self.assertFalse(evaluate(sample())["includes_printed_usage"])
        d=sample_v2()
        r=evaluate(d)
        self.assertTrue(r["pass"])
        self.assertTrue(r["includes_printed_usage"])
        self.assertEqual(r["issuers"]["NH"]["fields"]["original_amount"]["accuracy"],1)
        d["candidate"][0]["fields"]["original_amount"]["value"] *= -1
        self.assertFalse(evaluate(d)["pass"])

    def test_v2_missing_usage_truth_and_candidate(self):
        d=sample_v2()
        del d["truth"][0]["fields"]["original_amount"]
        with self.assertRaises(ValueError):evaluate(d)
        d=sample_v2(20)
        del d["candidate"][0]["fields"]["original_amount"]
        self.assertFalse(evaluate(d)["pass"])

    def test_v2_true_blank_unknown_and_derived_distinct(self):
        d=sample_v2()
        d["truth"][0]["fields"]["original_amount"]={"state":"blank"}
        d["candidate"][0]["fields"]["original_amount"]["value"]=0
        self.assertFalse(evaluate(d)["pass"])
        d["candidate"][0]["fields"]["original_amount"]["value"]=None
        self.assertTrue(evaluate(d)["pass"])
        for state in ("unknown","derived"):
            d=sample_v2()
            d["truth"][0]["fields"]["original_amount"]={"state":state}
            d["candidate"][0]["fields"]["original_amount"]={"status":"review"}
            r=evaluate(d)["issuers"]["NH"]["fields"]["original_amount"]
            self.assertEqual(r["source_"+state],1)
            self.assertEqual(r["value_denominator"],25)
            self.assertEqual(r["value_accuracy"],.96)
            d["candidate"][0]["fields"]["original_amount"]={"status":"approved","value":-1001}
            self.assertFalse(evaluate(d)["pass"])
    def test_perfect_all_issuers(self):
        r = evaluate(sample())
        self.assertTrue(r["pass"])
        self.assertTrue(r["all_four_issuers"])
        self.assertEqual(r["issuers"]["NH"]["row_accuracy"], 1)

    def test_missing_row_cannot_be_hidden_by_high_accuracy(self):
        d = sample(100)
        d["candidate"].pop(0)
        r = evaluate(d)["issuers"]["NH"]
        self.assertEqual(r["row_accuracy"], .99)
        self.assertEqual(r["missing_rows"], 1)
        self.assertFalse(r["pass"])

    def test_duplicate_and_unexpected_row(self):
        d = sample()
        d["candidate"].append(copy.deepcopy(d["candidate"][0]))
        extra = copy.deepcopy(d["candidate"][1])
        extra["physical_row"] = 999
        d["candidate"].append(extra)
        r = evaluate(d)["issuers"]["NH"]
        self.assertEqual(r["duplicate_rows"], 1)
        self.assertEqual(r["unexpected_rows"], 1)
        self.assertEqual(r["unsafe_approved_cells"], 3)
        self.assertFalse(r["pass"])

    def test_wrong_sign_and_zero_are_unsafe(self):
        d = sample()
        d["candidate"][0]["fields"]["principal"]["value"] *= -1
        d["candidate"][1]["fields"]["fee"]["value"] = False
        r = evaluate(d)["issuers"]["NH"]
        self.assertEqual(r["unsafe_approved_cells"], 2)
        self.assertFalse(r["pass"])

    def test_review_does_not_count_as_correct(self):
        d = sample(100)
        d["candidate"][0]["fields"]["fee"]["status"] = "review"
        r = evaluate(d)["issuers"]["NH"]
        self.assertEqual(r["fields"]["fee"]["accuracy"], .99)
        self.assertEqual(r.get("unsafe_approved_cells", 0), 0)
        self.assertTrue(r["pass"])

    def test_unknown_is_not_correct_or_safe_to_approve(self):
        d = sample()
        d["truth"][0]["fields"]["fee"] = {"state": "unknown"}
        r = evaluate(d)["issuers"]["NH"]
        self.assertEqual(r["fields"]["fee"]["correct"], 24)
        self.assertEqual(r["unsafe_approved_cells"], 1)
        d["candidate"][0]["fields"]["fee"] = {"status": "review"}
        self.assertEqual(evaluate(d)["issuers"]["NH"].get("unsafe_approved_cells", 0), 0)

    def test_true_blank_is_distinct_from_zero(self):
        d = sample()
        d["truth"][0]["fields"]["fee"] = {"state": "blank"}
        self.assertEqual(evaluate(d)["issuers"]["NH"]["unsafe_approved_cells"], 1)
        d["candidate"][0]["fields"]["fee"]["value"] = None
        self.assertTrue(evaluate(d)["pass"])

    def test_duplicate_truth_and_untrusted_provenance_rejected(self):
        d = sample()
        d["truth"].append(copy.deepcopy(d["truth"][0]))
        with self.assertRaises(ValueError):
            evaluate(d)
        d = sample()
        d["documents"][DOCS["NH"]]["kind"] = "ocr_output"
        with self.assertRaises(ValueError):
            evaluate(d)

    def test_declared_document_without_truth_blocks_pass(self):
        d = sample()
        d["documents"]["a" * 64] = {"issuer": "NH", "kind": "source_visual"}
        r = evaluate(d)
        self.assertFalse(r["pass"])
        self.assertEqual(r["issuers"]["NH"]["missing_truth_documents"], 1)
        self.assertEqual(r["issuers"]["NH"]["row_accuracy"], 1)
        self.assertTrue(evaluate(d, ["SHINHAN"])["pass"])

    def test_distinct_physical_row_swap_is_unsafe(self):
        d = sample()
        first, second = d["candidate"][:2]
        first["fields"], second["fields"] = second["fields"], first["fields"]
        r = evaluate(d)["issuers"]["NH"]
        self.assertFalse(r["pass"])
        self.assertEqual(r["unsafe_approved_cells"], 4)

    def test_missing_issuer_and_scoped_report(self):
        d = sample()
        d["truth"] = [r for r in d["truth"] if r["issuer"] != "SAMSUNG"]
        self.assertFalse(evaluate(d)["pass"])
        r = evaluate(d, ["NH"])
        self.assertTrue(r["pass"])
        self.assertFalse(r["all_four_issuers"])

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.json"
            path.write_text(json.dumps(sample()), encoding="utf-8")
            cmd = [sys.executable, str(Path(__file__).with_name("issuer_evaluation_gate.py")), str(path)]
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            d = sample()
            d["candidate"].pop()
            path.write_text(json.dumps(d), encoding="utf-8")
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 1)
            path.write_text("{}", encoding="utf-8")
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 2)


if __name__ == "__main__":
    unittest.main()
