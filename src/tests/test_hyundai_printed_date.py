import unittest
from unittest.mock import patch
import numpy as np
from hyundai_printed_date import attach

class Bitmap:
    def to_numpy(self): return np.full((1000,1000),255,dtype=np.uint8)
    def close(self): pass
class Page:
    def get_size(self): return (612, 792)
    def render(self, **kwargs): return Bitmap()
    def close(self): pass
class Pdf:
    def __init__(self, source): pass
    def __enter__(self): return self
    def __exit__(self,*a): pass
    def __len__(self): return 1
    def __getitem__(self,i): return Page()

class PrintedDateTests(unittest.TestCase):
    def run_case(self, read=("01/09",.95), mutate=lambda r: None, windows=None):
        rows=[dict(date="01-09",date_source=None,source_y=.2,
                   physical_row_id="1:compact:200",field_issues={"date":["year missing"]})]
        mutate(rows)
        pg=dict(page=1,image_path="unused",height=1000,width=1000)
        tokens=[dict(t="01.09",x=.1,y=.2,s=.99)]
        with patch("pypdfium2.PdfDocument",Pdf), \
             patch("hyundai_compact_money.lanes",return_value={"date":(.05,.15)}), \
             patch("card_table.page_tokens",return_value=tokens), \
             patch("hyundai_compact_money._read_crops",return_value=[read]):
            attach({"_source_pdf_bytes":b"test"},pg,{},rows,{},windows)
        return rows
    def test_agreement_is_review_only(self):
        r=self.run_case()[0]
        self.assertEqual(r["printed_month_day"],"01/09")
        self.assertEqual(r["date"],"01-09")
        self.assertIsNone(r["date_source"])
        self.assertTrue(r["field_issues"]["date"])
    def test_conflict_low_score_or_invalid_is_withheld(self):
        for read in [("01/08",.99),("01/09",.89),("01/09/2032",.99),("01/O9",.99)]:
            self.assertNotIn("printed_month_day",self.run_case(read)[0])
    def views(self, *texts):
        strip=np.full((20,1000),255,dtype=np.uint8)
        return {0:{i:(strip,[dict(text=v,x=55,y=5,w=60,h=10),dict(text="99",x=400,y=5,w=20,h=10)])
                   for i,v in enumerate(texts)}}
    def test_windows_agreement_replaces_only_the_crop_score(self):
        for read in [("01.09 본인카드",.80),("01.09 본인 가상이름이긴카드",.86)]:
            self.assertNotIn("printed_month_day",self.run_case(read)[0])
            r=self.run_case(read,windows=self.views("01.09본인카드"))[0]
            self.assertEqual(r["printed_month_day"],"01/09")
            self.assertTrue(r["field_issues"]["date"]);self.assertIsNone(r["date_source"])
    def test_any_conflicting_read_is_withheld(self):
        for read,texts in [(("01/08",.50),("01.09",)),(("01/09",.99),("01.08",)),
                           (("01/09",.80),("01.09","01.08"))]:
            self.assertNotIn("printed_month_day",self.run_case(read,windows=self.views(*texts))[0])
    def test_unreadable_windows_text_is_not_evidence(self):
        for text in ("","0109","01.093","13.40","본인01.09"):
            self.assertNotIn("printed_month_day",self.run_case(("01/09",.80),windows=self.views(text))[0])
    def test_unbound_or_full_date_is_never_changed(self):
        for field,value in [("physical_row_id",None),("date","2032-01-09"),
                            ("date_source","user"),("field_issues",{})]:
            r=self.run_case(mutate=lambda rows: rows[0].update({field:value}))[0]
            self.assertNotIn("printed_month_day",r)
    def test_duplicate_physical_ids_withheld(self):
        def duplicate(rows):
            rows.append(dict(rows[0],source_y=.3))
        self.assertTrue(all("printed_month_day" not in r for r in self.run_case(mutate=duplicate)))

if __name__=="__main__": unittest.main()
