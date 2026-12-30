"""Synthetic-only integration tests for automatic dispatch and repeated-page safety."""
import unittest
from copy import deepcopy
from dispatch import identify,parse_document
from test_shinhan_kb import synthetic_sh,token
class DispatchTests(unittest.TestCase):
    def test_unambiguous(self):
        d=synthetic_sh()
        d["pages"][0]["tokens"] += [token("신한카드",.14,.018)]
        self.assertEqual(identify(d)[0],"SHINHAN")
        r=parse_document(d);self.assertEqual(r["source_page_count"],1);self.assertEqual(r["issuer"],"SHINHAN");self.assertEqual(len(r["rows"]),2);self.assertEqual(r["physical_required_pages"],[1]);self.assertEqual(r["errors"],["1쪽 독립 원본 물리행 증거를 확인하지 못했습니다."])
    def test_brand_alone_is_not_enough(self):
        d={"schema":1,"pages":[{"page":1,"width":1000,"height":1000,"tokens":[token("신한카드",.14,.50)]}]}
        self.assertIsNone(identify(d)[0])
        with self.assertRaises(ValueError):parse_document(d)
    def test_duplicate_full_page_blocks(self):
        d=synthetic_sh();d["pages"][0]["tokens"] += [token("신한카드",.14,.018)]
        second=deepcopy(d["pages"][0]);second["page"]=2;d["pages"].append(second)
        self.assertTrue(any("전체 판독 결과가 같아" in x for x in parse_document(d)["errors"]))
    def test_shifted_duplicate_scan(self):
        d=synthetic_sh();d["pages"][0]["tokens"] += [token("신한카드",.14,.018)]
        second=deepcopy(d["pages"][0]);second["page"]=2
        for t in second["tokens"]:t["box"]=[v+3 for v in t["box"]]
        d["pages"].append(second)
        self.assertTrue(any("문자열 반복" in x for x in parse_document(d)["errors"]))
    def test_mixed_issuer(self):
        d=synthetic_sh();d["pages"][0]["tokens"] += [token("신한카드",.14,.018)]
        d["pages"].append({"page":2,"width":1000,"height":1000,"tokens":[token("현대카드",.11,.02),token("예상적립할인",.60,.1),token("결제상세",.40,.2)]})
        self.assertTrue(any("다른 카드사" in x for x in parse_document(d,"SHINHAN")["errors"]))
    def test_incomplete_pages(self):
        d=synthetic_sh();d["pages"][0]["page"]=2
        with self.assertRaises(ValueError):parse_document(d)
if __name__=="__main__":unittest.main()
