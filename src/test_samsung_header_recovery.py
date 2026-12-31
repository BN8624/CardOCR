"""Merged-header recovery: synthetic images/labels only, no real fixtures."""
import copy
import tempfile
import types
import sys
from pathlib import Path
import unittest
from unittest.mock import patch
import cv2
import numpy as np
from samsung_anchor_grid import discover,discover_cancel,recover_merged_header,HeaderEvidenceError
from samsung_grid import extract
from samsung_parser import parse
from samsung_row_witness import validate_witness
from test_samsung_anchor_grid import canvas

def merged_canvas(sections=('normal',),counts=(2,),cancel=False,transform=None):
    p,im=canvas(sections,counts,cancel)
    dd=next(t for t in p['tokens'] if t['text']=='이용일')
    cc=next(t for t in p['tokens'] if t['text']=='이용카드')
    # Fake glyphs stand in for OCR's physical header ink. The injected
    # recognizer tests proof logic, not a recognition model's accuracy.
    for t,label in ((dd,'ABC'),(cc,'DEFG')):
        b=t['box'];x=(b[0]+b[2])/2;y=(b[1]+b[3])/2
        w,h=cv2.getTextSize(label,cv2.FONT_HERSHEY_SIMPLEX,.43,1)[0]
        cv2.putText(im,label,(round(x-w/2),round(y+h/2)),cv2.FONT_HERSHEY_SIMPLEX,.43,0,1,cv2.LINE_AA)
    b=[dd['box'][0]-6,dd['box'][1]-5,cc['box'][2]+9,dd['box'][3]+8]
    p['tokens']=[t for t in p['tokens'] if t is not dd and t is not cc]
    p['tokens'].append({'text':'이용일이용카드','score':.99,'box':b})
    if transform:
        sx,dx,dy=transform
        im=cv2.warpAffine(im,np.float32([[sx,0,dx],[0,1,dy]]),(im.shape[1],im.shape[0]),borderValue=255)
        for t in p['tokens']:
            a,b,c,d=t['box'];t['box']=[a*sx+dx,b+dy,c*sx+dx,d+dy]
    return p,im

def rec_ok(crops):
    # Both actual crops must contain separated foreground (not fabricated
    # from the combined recognized label) and be non-overlapping.
    assert len(crops)==2 and all(c.ndim==3 and np.any(c<225) for c in crops)
    return [('이용일',.99),('이용카드',.99)]

class MergedHeaderRecovery(unittest.TestCase):
    def test_independent_crops_recover_three_sections_and_shifted_layout(self):
        cases=[(('normal',),(1,),False,None),(('inst',),(2,),True,None),
               (('normal','inst'),(3,4),False,(.94,15,17))]
        for sections,counts,cancel,transform in cases:
            with self.subTest(sections=sections):
                p,im=merged_canvas(sections,counts,cancel,transform)
                frozen=copy.deepcopy(p)
                with self.assertRaises(HeaderEvidenceError):discover(p,im)
                recovered=recover_merged_header(p,im,rec_ok)
                self.assertEqual(p,frozen)
                g=discover(recovered,im)
                self.assertEqual(g['diagnostics']['row_count'],sum(counts))
                self.assertFalse(g['diagnostics']['anchor_ambiguous'])
                c=discover_cancel(g);self.assertEqual(len(c['rows']),2 if cancel else 0)

    def test_no_visible_gap_or_duplicate_candidate_cannot_recover(self):
        for problem in ('bridge','duplicate','blank','missing_head','competing','outside'):
            with self.subTest(problem=problem):
                p,im=merged_canvas()
                t=next(t for t in p['tokens'] if t['text']=='이용일이용카드')
                l,a,r,b=map(round,t['box'])
                if problem=='bridge':cv2.line(im,(l+1,(a+b)//2),(r-2,(a+b)//2),0,2)
                elif problem=='duplicate':p['tokens'].append(copy.deepcopy(t))
                elif problem=='blank':im[a:b,l:r]=255
                elif problem=='missing_head':p['tokens']=[v for v in p['tokens'] if v['text']!='원금']
                elif problem=='competing':p['tokens'].append({'text':'이용일','score':1,'box':[63,76,92,88]})
                elif problem=='outside':t['box']=[l,a+400,r,b+400]
                with self.assertRaises(HeaderEvidenceError):recover_merged_header(p,im,rec_ok)

    def test_wrong_swapped_low_or_nonfinite_recrop_rejected(self):
        p,im=merged_canvas()
        for result in ([('이용일',.99),('이용카드',.79)],[('이용카드',.99),('이용일',.99)],
                       [('이용일',float('nan')),('이용카드',.99)],[('이용일',.99),('다른글자',.99)]):
            with self.subTest(result=result):
                with self.assertRaises(HeaderEvidenceError):recover_merged_header(p,im,lambda z:result)

    def test_header_overhang_tightened_only_by_visible_glyph_band(self):
        p,im=merged_canvas()
        t=next(v for v in p['tokens'] if v['text']=='원금')
        x=(t['box'][0]+t['box'][2])/2
        cv2.putText(im,'ABC',(round(x-13),96),cv2.FONT_HERSHEY_SIMPLEX,.43,0,1,cv2.LINE_AA)
        t['box'][1]=82;t['box'][3]=105
        recovered=recover_merged_header(p,im,rec_ok)
        q=next(v for v in recovered['tokens'] if v['text']=='원금')
        self.assertLess(q['box'][3],101)
        self.assertEqual(t['box'][3],105)
        self.assertEqual(discover(recovered,im)['diagnostics']['row_count'],2)

    def test_unread_page_is_explicit_and_never_covered(self):
        p,im=merged_canvas();p['page']=4
        with patch.dict(sys.modules,{'ocr_worker':types.SimpleNamespace(make_engine=lambda _t:None,
                        recognize_crops=lambda _e,z:[('',0)]*len(z))}),patch('samsung_grid.extract',side_effect=ValueError('fake failure')):
            out=parse({'pages':[p]})
        self.assertEqual(out['rows'],[])
        self.assertEqual(out['covered_pages'],[])
        self.assertEqual([z['page'] for z in out['unread_pages']],[4])
        self.assertTrue(out['errors'])
    def test_entry_preserves_rows_review_only_and_old_path(self):
        p,im=merged_canvas(('inst',),(2,),True)
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'fake.png';cv2.imwrite(str(f),im);p['image_path']=str(f)
            called=[]
            def recognize(_e,z):
                if not called:called.append(len(z));return rec_ok(z)
                return [('',0)]*len(z)
            with patch.dict(sys.modules,{'ocr_worker':types.SimpleNamespace(recognize_crops=recognize)}):
                g=extract(p,None)
            self.assertEqual(called,[2]); self.assertTrue(g['merged_header_recrop_verified'])
            self.assertTrue(validate_witness(g));self.assertFalse(g['physical_separator_verified'])
            self.assertEqual(len(g['adjustment_rows']),2)
            p['samsung_grid']=g;parsed=parse({'pages':[p]})
            self.assertEqual(len(parsed['rows']),2)
            self.assertEqual(len(parsed['adjustments']),2)
            self.assertTrue(parsed['errors'])

if __name__=='__main__':unittest.main()
