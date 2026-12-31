"""Artificial NH installment-price table scope, with source pixels and core CLI."""
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from nh_parser import parse, normalize, table_scope
from nh_gap import independent_rows, recover_review
from test_nh_parser import fixture, token
from test_audit7_core_entry import CORE, run_core
from test_audit6_core_entry import cells

TITLE = "할부가격(할부원금+전체 할부기간 동안의 할부수수료 총액) 상세"
HEADS = [
    ("이용일",.077),("이용카드",.17),("이용가맹점",.28),("개월",.565),
    ("원금",.65),("수수료",.72),("할부가격",.88),
]


def extra(y=.37, *, title=True, header=HEADS, label=TITLE, score=.99):
    out=[]
    if title:
        h=token(label,.30,y-.05,.40)
        h["score"]=score
        out.append(h)
    out.extend(token(text,x,y-.025) for text,x in header)
    out.extend([token("2032-02-03",.08,y),token("가상별도정보",.20,y),
                token(770,.43,y),token("2/1",.565,y),token(385,.65,y),
                token(0,.72,y),token(770,.88,y)])
    return out


def no_final(d):
    p=d["pages"][1]
    p["tokens"]=[t for t in p["tokens"] if not .255<t["box"][1]/1000<.270]
    return d


def add_page(d, *, title=True, header=HEADS, beginning=.10):
    d["pages"][0]["tokens"][-1]["text"]="[1/3]PAGE"
    d["pages"][1]["tokens"][-1]["text"]="[2/3]PAGE"
    d["pages"].append({"page":3,"width":1000,"height":1000,
                       "tokens":extra(beginning,title=title,header=header)+[token("[3/3]PAGE",.82,.97)]})
    return d


def pixels(path, ys):
    image=np.full((1000,1000),255,np.uint8)
    for y in ys:
        cy=round(y*1000)
        for xa,xb in ((64,87),(610,659)):
            image[cy-4:cy+4,xa:xb]=0
    assert cv2.imwrite(str(path),image)
    return path


class TableScopeTest(unittest.TestCase):
    def assert_only_billing(self,r):
        self.assertEqual(len(r["rows"]),2)
        self.assertEqual([x["billed_principal"] for x in r["rows"]],[90,-5])
        self.assertEqual([x["fee"] for x in r["rows"]],[9,0])
        self.assertEqual(sum(row["billed_amount"] for row in r["rows"]),94)

    def test_actual_label_total_and_appendix(self):
        d=fixture()
        for t in d["pages"][1]["tokens"]:
            if t["text"]=="합계":t["text"]="총계"
        d["pages"][1]["tokens"]+=extra()
        r=parse(d);self.assert_only_billing(r)
        self.assertFalse(r["errors"]);self.assertTrue(all(c["ok"] for c in r["checks"]))

    def test_missing_final_title_and_headers_stop(self):
        d=no_final(fixture())
        d["pages"][1]["tokens"]+=extra()
        r=parse(d);self.assert_only_billing(r)
        self.assertTrue(any("마지막 상세 합계" in e for e in r["errors"]))
        self.assertTrue(r["checks"][-1]["ok"]) # cover only does not excuse missing final

    def test_missing_total_label_no_fake_transaction(self):
        d=fixture()
        d["pages"][1]["tokens"]=[t for t in d["pages"][1]["tokens"] if t["text"]!="합계"]
        d["pages"][1]["tokens"]+=extra()
        r=parse(d);self.assert_only_billing(r);self.assertTrue(r["errors"])

    def test_missing_appendix_title_complete_header(self):
        d=no_final(fixture());d["pages"][1]["tokens"]+=extra(title=False)
        s=table_scope(normalize(d["pages"][1]))[0]
        self.assertTrue(s.confirmed)
        r=parse(d);self.assert_only_billing(r);self.assertTrue(r["errors"])

    def test_partial_title_corroboration_and_unconfirmed_boundary(self):
        partial=[x for x in HEADS if x[0]!="이용일"]
        d=no_final(fixture());d["pages"][1]["tokens"]+=extra(header=partial)
        self.assertTrue(table_scope(normalize(d["pages"][1]))[0].confirmed)
        r=parse(d);self.assert_only_billing(r);self.assertTrue(r["errors"])
        for kw in ({"title":False,"header":partial},{"header":[]},{"header":partial,"score":.3}):
            with self.subTest(kw=kw):
                d=no_final(fixture());d["pages"][1]["tokens"]+=extra(**kw)
                sc=table_scope(normalize(d["pages"][1]))
                self.assertFalse(sc[0].confirmed);self.assertTrue(sc[5])
                r=parse(d);self.assert_only_billing(r)
                self.assertTrue(any("별도 할부가격 상세 범위 미확정" in e for e in r["errors"]))

    def test_title_like_merchant_is_not_heading(self):
        d=fixture()
        for t in d["pages"][1]["tokens"]:
            if t["text"]=="예시상회":t["text"]="할부가격 상세"
        self.assertFalse(table_scope(normalize(d["pages"][1]))[0].present)
        r=parse(d);self.assert_only_billing(r)
        self.assertFalse(r["errors"])

    def test_appendix_only_after_complete_statement(self):
        d=add_page(fixture());r=parse(d);self.assert_only_billing(r)
        self.assertFalse(r["errors"])
        self.assertEqual(r["covered_pages"],[2])
        self.assertEqual([x["page"] for x in r["excluded_pages"]],[1,3])

    def test_appendix_only_does_not_excuse_missing_total_or_footer(self):
        for variant in ("missing_total","wrong_footer","late_heading"):
            with self.subTest(variant=variant):
                d=add_page(no_final(fixture()) if variant=="missing_total" else fixture(),
                           beginning=.45 if variant=="late_heading" else .10)
                if variant=="wrong_footer":d["pages"][-1]["tokens"][-1]["text"]="[2/3]PAGE"
                r=parse(d);self.assert_only_billing(r);self.assertTrue(r["errors"])
                if variant=="late_heading":self.assertNotIn(3,[x["page"] for x in r["excluded_pages"]])

    def test_resumed_primary_is_uncertain(self):
        d=fixture();d["pages"][1]["tokens"]+=extra()
        d["pages"][1]["tokens"] += [token(v,x,.66) for v,x in (
            ("가맹점명",.235),("이용금액",.415),("결제후잔액",.896),("원금",.633))]
        r=parse(d);self.assert_only_billing(r)
        self.assertTrue(any("별도 할부가격 상세 범위 미확정" in e for e in r["errors"]))

    def test_physical_witness_never_counts_appendix_rows(self):
        d=no_final(fixture())
        d["pages"][1]["tokens"]=[t for t in d["pages"][1]["tokens"] if not .215<t["box"][1]/1000<.23]
        d["pages"][1]["tokens"]+=extra()
        with tempfile.TemporaryDirectory() as td:
            # The separate schedule is deliberately also a two-ink-lane row.
            path=pixels(Path(td)/"fake.png",[.12,.16,.37])
            centers=independent_rows(d["pages"][1],path)
            self.assertIsNotNone(centers)
            self.assertEqual(len(centers),2)
            self.assertTrue(all(abs(a-b)<.002 for a,b in zip(centers,[.12,.16])))

    def test_gap_recovery_excludes_confirmed_appendix(self):
        d=add_page(fixture())
        d["pages"][0]["tokens"].append(token("결제계좌 00*****31",.22,.27))
        for p in d["pages"]:p["page"]+=1
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)
            paths={3:pixels(f/"current.png",[.12,.16]),4:pixels(f/"schedule.png",[.10])}
            r=recover_review(d,4,[1],True,paths)
        self.assert_only_billing(r)
        self.assertEqual(r["covered_pages"],[3])
        self.assertEqual([v["page"] for v in r["excluded_pages"]],[2,4])
        self.assertEqual(len(r["physical_pages"][0]["row_ids"]),2)

    def test_actual_core_appendix_does_not_add_billing_rows(self):
        from dispatch import parse_document
        self.assertTrue(CORE.is_file(), "Build main Rust core first")
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)
            for bad in (False,True):
                d=no_final(fixture()) if bad else fixture()
                d["pages"][1]["tokens"]+=extra()
                page=d["pages"][1]
                page.update(image_path=str(pixels(f/"fake.png",[.12,.16,.37])),
                            source="verified_text_layer")
                r=parse_document(d,"NH")
                self.assert_only_billing(r)
                self.assertEqual(len(r["physical_pages"][0]["row_ids"]),2)
                rc,summary,out=run_core(CORE,r,f,"bad" if bad else "good",review=True)
                self.assertEqual(rc,2 if bad else 0)
                self.assertEqual(summary["rows"],2)
                if bad:
                    self.assertFalse(out.exists())
                    self.assertTrue(summary["review_saved"])
                    c=cells(Path(summary["output"]))
                else:
                    self.assertTrue(out.exists())
                    self.assertFalse(summary["review_saved"])
                    c=cells(out)
                    self.assertEqual(c["L2"][0],"90");self.assertEqual(c["L3"][0],"-5")
                self.assertFalse(any(k=="A4" for k in c))


    def test_actual_core_appendix_only_page_and_bad_footer(self):
        from dispatch import parse_document
        self.assertTrue(CORE.is_file(), "Build main Rust core first")
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)
            for bad in (False,True):
                d=add_page(fixture())
                if bad:d["pages"][2]["tokens"][-1]["text"]="[2/3]PAGE"
                page=d["pages"][1]
                page.update(image_path=str(pixels(f/"table.png",[.12,.16])),
                            source="verified_text_layer")
                r=parse_document(d,"NH")
                self.assert_only_billing(r)
                self.assertEqual(r["physical_required_pages"],[2])
                self.assertEqual([x["page"] for x in r["excluded_pages"]],[1,3])
                rc,summary,out=run_core(CORE,r,f,"wrong_footer" if bad else "separate",
                                        review=True)
                self.assertEqual(rc,2 if bad else 0)
                self.assertEqual(summary["rows"],2)
                self.assertEqual(out.exists(),not bad)


if __name__=="__main__":
    unittest.main(verbosity=2)
