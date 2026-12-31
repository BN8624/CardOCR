import hashlib
import io
import unittest
from openpyxl import Workbook
from issuer_xlsx_adapter import extract, NORMAL, REVIEW

class AdapterTests(unittest.TestCase):
    def fixture(self, sheet=NORMAL, extra=None, monetary=1000):
        w=Workbook(); s=w.active; s.title=sheet
        if sheet==REVIEW: w.create_sheet("검토필요")
        if extra: w.create_sheet(extra)
        s["A1"]="카드사"; s["L1"]="당월 결제원금"; s["M1"]="당월 수수료"; s["N1"]="당월 결제금액"
        s["A2"]="농협"; s["L2"]=monetary; s["M2"]=0
        b=io.BytesIO(); w.save(b); data=b.getvalue()
        mapping={"schema":1,"kind":"independent_source_row_mapping","workbook_sha256":hashlib.sha256(data).hexdigest(),
                 "rows":[{"sheet":sheet,"excel_row":2,"issuer":"NH","document":"a"*64,"page":3,"physical_row":7}]}
        return data,mapping

    def test_normal_and_review(self):
        for sheet in (NORMAL,REVIEW):
            b,m=self.fixture(sheet)
            row=extract(b,m)[0]
            self.assertEqual(row["physical_row"],7)
            self.assertEqual(row["fields"]["fee"],{"status":"approved","value":0})
            self.assertEqual(row["fields"]["billed"],{"status":"review"})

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
