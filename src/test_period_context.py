"""Synthetic user context checks; no statement data."""
import unittest
from period_context import *
class PeriodContextTests(unittest.TestCase):
    def test_explicit(self):
        data=parse_segments_text("4,2032-02,2031; 1,2032-01,2031",True)
        self.assertEqual([x["start_page"] for x in data],[1,4])
        self.assertEqual(data[0]["transaction_year"],2031)
    def test_month_alone_leaves_the_year_to_each_row(self):
        data=parse_segments_text("1,2032-01; 4,2032-02",True)
        self.assertEqual([(x["start_page"],x["statement_month"],x["transaction_year"]) for x in data],[(1,"2032-01",None),(4,"2032-02",None)])
    def test_scan_day_comes_only_from_a_scanner_name(self):
        from datetime import date
        self.assertEqual(scan_date("SKM_36725010316190(1).pdf"),date(2025,1,3))
        for name in ["card.pdf","SKM_36725133116190.pdf","SKM_36799010316190.pdf","SKM_3672501031619.pdf","x36725010316190.pdf"]:
            self.assertIsNone(scan_date(name))
    def test_attested_required(self):
        with self.assertRaises(ValueError):parse_segments_text("1,2032-01,2031",False)
    def test_invalid_or_duplicate(self):
        for text in ["1,2032-13,2031","1,2032-03,0000","1,2032-01,2031;1,2032-02,2031","0,2032-01,2031"]:
            with self.assertRaises(ValueError):parse_segments_text(text,True)
    def test_extra_keys(self):
        with self.assertRaises(ValueError):validate_segments([{"start_page":1,"statement_month":"2032-01","transaction_year":2031,"attestation":True,"extra":"bad"}])
    def test_no_guess_context_absent(self):
        self.assertEqual(load_segments(None),[])
        self.assertEqual(parse_segments_text("",False),[])
if __name__=="__main__":unittest.main()
