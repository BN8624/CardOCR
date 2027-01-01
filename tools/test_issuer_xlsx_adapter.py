import hashlib
import io
import unittest
from openpyxl import Workbook
from issuer_xlsx_adapter import extract, NORMAL, REVIEW
from issuer_evaluation_gate import evaluate

class AdapterTests(unittest.TestCase):
    def fixture(self, sheet=NORMAL, extra=None, monetary=1000, review_locations=(), review_kind="거래", summary=True, after_summary=None, usage_header="이용금액", usage=-1000):
        w=Workbook(); s=w.active; s.title=sheet
        if sheet==REVIEW:
            review=w.create_sheet("검토필요")
            review["B5"]="Excel 위치"; review["D5"]="미확정 항목"
            for i, location in enumerate(review_locations, 6):
                if location == "": continue
                review.cell(i,1,review_kind)
                if location is not None: review.cell(i,2,location)
                review.cell(i,4,"당월 결제원금")
            if summary:
                for c, header in enumerate(("원문 검산 항목", "인쇄값 판독 후보",
                    "확정합(부분합)", "차액(인쇄−확정합)", "미확정 개수", "검산 범위 행수", "상태"), 1):
                    review.cell(8+len(review_locations),c,header)
                if after_summary is not None:
                    review.cell(9+len(review_locations),1,after_summary[0])
                    review.cell(9+len(review_locations),2,after_summary[1])
                    review.cell(9+len(review_locations),7,"원문 미확정")
        if extra: w.create_sheet(extra)
        s["A1"]="카드사"; s["L1"]="당월 결제원금"; s["M1"]="당월 수수료"; s["N1"]="당월 결제금액"
        s["A2"]="농협"; s["L2"]=monetary; s["M2"]=0; s["F1"]=usage_header; s["F2"]=usage
        b=io.BytesIO(); w.save(b); data=b.getvalue()
        mapping={"schema":1,"kind":"independent_source_row_mapping","workbook_sha256":hashlib.sha256(data).hexdigest(),
                 "rows":[{"sheet":sheet,"excel_row":2,"issuer":"NH","document":"a"*64,"page":3,"physical_row":7}]}
        return data,mapping

    def test_v2_usage_signed_and_review_flag(self):
        b,m=self.fixture()
        self.assertNotIn("original_amount",extract(b,m)[0]["fields"])
        self.assertEqual(extract(b,m,2)[0]["fields"]["original_amount"],{"status":"approved","value":-1000})
        b,m=self.fixture(REVIEW,review_locations=(REVIEW+"!F2",))
        self.assertEqual(extract(b,m,2)[0]["fields"]["original_amount"],{"status":"review"})
        b,m=self.fixture(usage=None)
        self.assertEqual(extract(b,m,2)[0]["fields"]["original_amount"],{"status":"review"})

    def test_v2_requires_usage_label_and_rejects_adjustment_sheet(self):
        for b,m in (self.fixture(usage_header=None),self.fixture(usage="=-1000"),
                    self.fixture(extra="참고_별도조정")):
            with self.assertRaises(ValueError):extract(b,m,2)

    def test_normal_and_review(self):
        for sheet in (NORMAL,REVIEW):
            b,m=self.fixture(sheet)
            row=extract(b,m)[0]
            self.assertEqual(row["physical_row"],7)
            self.assertEqual(row["fields"]["fee"],{"status":"approved","value":0})
            self.assertEqual(row["fields"]["billed"],{"status":"review"})

    def test_explicit_review_overrides_populated_money(self):
        for col, field in (("L","principal"),("M","fee")):
            with self.subTest(col=col):
                b,m=self.fixture(REVIEW,review_locations=(REVIEW+"!"+col+"2",))
                row=extract(b,m)[0]
                self.assertEqual(row["fields"][field],{"status":"review"})
                other="fee" if field=="principal" else "principal"
                self.assertEqual(row["fields"][other]["status"],"approved")

    def test_row_only_review_and_bad_locations_fail_closed(self):
        b,m=self.fixture(REVIEW,review_locations=(REVIEW+" 2행",))
        self.assertTrue(all(f["status"]=="review" for f in extract(b,m)[0]["fields"].values()))
        for location in (None, REVIEW+"!L9", REVIEW+"!L0", REVIEW+"!ZZZ2", REVIEW+"!V2", "L2", "other!L2"):
            b,m=self.fixture(REVIEW,review_locations=(location,))
            with self.subTest(location=location), self.assertRaises(ValueError):
                extract(b,m)

    def test_unknown_kind_and_missing_boundary_rejected(self):
        for kind, summary in (("거래 ", True), ("unknown", True), ("거래", False)):
            b,m=self.fixture(REVIEW,review_locations=("L2",),review_kind=kind,summary=summary)
            with self.subTest(kind=kind,summary=summary), self.assertRaises(ValueError):
                extract(b,m)

    def test_malformed_issue_after_summary_rejected(self):
        for kind, location in (("거래 ", "L2"), ("unknown", "L2"),
                               ("거래", REVIEW+"!L2")):
            b,m=self.fixture(REVIEW,after_summary=(kind,location))
            with self.subTest(kind=kind,location=location), self.assertRaises(ValueError):
                extract(b,m)

    def test_review_after_empty_line_is_not_ignored(self):
        b,m=self.fixture(REVIEW,review_locations=("",REVIEW+"!L2"))
        self.assertEqual(extract(b,m)[0]["fields"]["principal"],{"status":"review"})

    def test_flagged_cell_cannot_pass_gate(self):
        b,m=self.fixture(REVIEW,review_locations=(REVIEW+"!L2",))
        candidate=extract(b,m)
        # Complete remaining cells so the flag alone blocks an otherwise passing row.
        candidate[0]["fields"]["billed"]={"status":"approved","value":1000}
        doc="a"*64
        truth=[{"issuer":"NH","document":doc,"page":3,"physical_row":7,
                "fields":{"principal":{"state":"value","value":1000},
                          "fee":{"state":"value","value":0},
                          "billed":{"state":"value","value":1000}}}]
        report=evaluate({"schema":1,"documents":{doc:{"issuer":"NH","kind":"source_visual"}},
                         "truth":truth,"candidate":candidate},["NH"])
        self.assertFalse(report["pass"])

    def test_no_mapping_and_hash_mismatch(self):
        b,m=self.fixture()
        m["rows"]=[]
        with self.assertRaises(ValueError): extract(b,m)
        m["workbook_sha256"]="wrong"
        with self.assertRaises(ValueError): extract(b,m)

    def test_formula_adjustment_and_duplicate_rejected(self):
        for b,m in (self.fixture(monetary="=1000"),self.fixture(extra="참고_별도조정")):
            with self.assertRaises(ValueError): extract(b,m)
        b,m=self.fixture()
        m["rows"].append(dict(m["rows"][0]))
        with self.assertRaises(ValueError): extract(b,m)

if __name__=="__main__": unittest.main()
