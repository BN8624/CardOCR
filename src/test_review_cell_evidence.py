"""Synthetic review semantics: uncertainty is not a value or an authoritative zero."""
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
import cv2
from types import SimpleNamespace
import numpy as np
from card_table import start,raw_cell_blank,optional_evidence,collect_row_issues,verified_sum,Table,source_val,field,clean
class ReviewEvidence(unittest.TestCase):
    def test_blank_vs_unreadable(self):
        r=start('SHINHAN','synthetic')
        tab=SimpleNamespace(img=np.full((1000,1000),255,dtype=np.uint8),h=1000,w=1000,ts=[],deskew_angle=0)
        c={'fee':['',0,'',-1.],'adj':['',0,'',-1.]}
        cols={'fee':(.1,.2),'adj':(.3,.4)}
        tab.img[95:105,320:325]=190
        issues={}
        blanks=optional_evidence(r,{'fee':None,'benefit_amount':None},issues,tab,.1,cols,c,'1쪽 1행',{'fee':'fee','benefit_amount':'adj'},.01)
        self.assertEqual(blanks,['fee']);self.assertIn('benefit_amount',issues)
        self.assertIsNone(verified_sum([{'benefit_amount':None,'field_issues':issues,'confirmed_blank_fields':blanks}],'benefit_amount'))
        self.assertEqual(verified_sum([{'fee':None,'field_issues':issues,'confirmed_blank_fields':blanks}],'fee'),0)
    def test_token_only_never_confirmed(self):
        r=start('KB','synthetic');issues={}
        tab=SimpleNamespace(img=None,ts=[])
        self.assertEqual(optional_evidence(r,{'fee':None},issues,tab,.1,{'fee':(.1,.2)},{'fee':['',0,'',0]},'1쪽 1행',{'fee':'fee'},.01),[])
        self.assertIn('fee',issues)
    def test_multiple_fields(self):
        r={'errors':['1쪽 1행 가맹점 재판독 불일치/저신뢰','1쪽 1행 원금 판독 불가','1쪽 2행 이용일 판독 불가','1쪽 합계 불일치']}
        self.assertEqual(set(collect_row_issues(r,0,'1쪽 1행',{'가맹점':'merchant','원금':'billed_principal','이용일':'date'})),{'merchant','billed_principal'})
    def test_present_candidate_still_unverified(self):
        self.assertIsNone(verified_sum([{'fee':10,'field_issues':{'fee':['저신뢰']}}],'fee'))
    def test_deskew_bounds_move_with_pixels_and_token_centers(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"virtual.png"
            # A fixed 1.09 degree page-wide rule estimate, independently test
            # the deskew coordinate transformation rather than OCR inference.
            rules=np.array([[[100,90,600,100]],[[100,130,600,140]],[[100,170,600,180]]],dtype=np.int32)
            for coords,expected in [([452,90,515,110],"VirtualShop"),
                                    ([394,90,460,110],"")]:
                with self.subTest(bounds=coords):
                    box=coords
                    im=np.full((1400,1000),255,np.uint8)
                    cv2.rectangle(im,(box[0]+2,box[1]+2),(box[2]-2,box[3]-2),0,-1)
                    cv2.imwrite(str(path),im)
                    p=dict(width=1000,height=1400,image_path=str(path),
                           tokens=[dict(text="VirtualShop",score=.99,box=box)])
                    with patch("cv2.HoughLinesP",return_value=rules):
                        tab=Table(p)
                    self.assertGreater(tab.deskew_angle,0)
                    tok=tab.ts[0]
                    text,score=source_val(tab.ts,tok["y"],.4,.5,.005)
                    self.assertEqual(text,expected)
                    # The independently read crop must agree. A missing source
                    # reading cannot become a verified merchant.
                    r=start("SHINHAN","synthetic")
                    field(r,[text,score,"VirtualShop",.99],"merchant",clean,True)
                    self.assertEqual(bool(r["errors"]),not bool(expected))

    def test_raw_blank_rejects_ocr_presence(self):
        tab=SimpleNamespace(img=np.full((1000,1000),255,dtype=np.uint8),h=1000,w=1000,ts=[],deskew_angle=0)
        self.assertFalse(raw_cell_blank(tab,.1,(.1,.2),['0',.9,'',-1.],.01))
if __name__=='__main__':unittest.main()
