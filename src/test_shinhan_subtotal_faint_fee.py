"""Synthetic geometry/dual-read contract for pale Shinhan subtotals and fees.
All tokens and amounts invented. No real document files in these fixtures.
"""
import unittest,tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
import cv2 as cv
import shinhan_parser as sh
from card_table import Table,page_tokens,source_val
from fee_date_policy import apply_blank_adjustment_dates
from test_shinhan_kb import row,token
from test_shinhan_fee import fake_fees


def fixture():
    d=fake_fees();p=d['pages'][0]
    for t in p['tokens']:
        y=(t['box'][1]+t['box'][3])/2000
        if t['text']=='335원':t['text']='325원'
        elif abs(y-.23)<.002 and t['text']=='10':t['text']='0'
        elif abs(y-.29)<.002 and t['text']=='30':t['text']='20'
        elif abs(y-.36)<.002 and t['text']=='330':t['text']='320'
    p['tokens']+=row([(.23,'일시불(생활형 정기결제) 소계'),(.51,'200')],.150)
    p['tokens']+=row([(.23,'일시불(일반) 소계'),(.51,'100')],.183)
    p['tokens']+=row([(.38,'7700')],.230)
    return d


class SyntheticRaster(Table):
    """Actual projection/morphology on invented glyph bands; two OCR reads mocked."""
    def __init__(self,p):
        self.ts=page_tokens(p);self.h=p['height'];self.w=p['width'];self.cv=cv;self.np=np;self.deskew_angle=0.
        self.ts+=page_tokens({'width':self.w,'height':self.h,'tokens':p.get('ocr_only_tokens',[])})
        self.img=np.full((self.h,self.w),255,np.uint8);self.bad=p.get('bad_read')
        for t in page_tokens({'width':self.w,'height':self.h,'tokens':p['tokens']+p.get('unrecognized_tokens',[])}):
            x,y=round(t['x']*self.w),round(t['y']*self.h)
            # Distinct invented physical glyph strokes. At subtotal and fee
            # positions the independent secondary mask must find light ink.
            gray=194 if any(abs(t['y']-z)<.002 for z in (.15,.183,.20,.29)) or abs(t['y']-.23)<.002 and .469<t['x']<.54 else 40
            self.img[y-3:y+3,x-7:x+7]=gray
        for x,y,gray in p.get('near_white',[]):
            xx,yy=round(x*self.w),round(y*self.h)
            self.img[yy-2:yy+3,xx-2:xx+3]=gray
        self.ink=(self.img<174).astype('uint8')*255
    def cells(self,ys,cols,dy):
        out=[]
        for y in ys:
            rec={}
            for k,(lo,hi) in cols.items():
                v,q=source_val(self.ts,y,lo,hi,dy)
                ink=self.ink[max(0,int((y-dy)*self.h)):min(self.h,int((y+dy)*self.h)),int(lo*self.w):int(hi*self.w)]
                second=v if v and np.any(ink) else ''
                if self.bad and abs(y-self.bad[0])<.004 and k==self.bad[1]:second=self.bad[2]
                rec[k]=[v,q,second,.98 if second else -1.]
            out.append(rec)
        return out


def parsed(doc=None):
    with patch.object(sh,'Table',SyntheticRaster):
        return sh.parse(fixture() if doc is None else doc)


class SubtotalAndFee(unittest.TestCase):
    def test_pale_nested_totals_and_printed_original_zero_principal(self):
        r=parsed();self.assertEqual(r['errors'],[])
        self.assertEqual(len(r['rows']),4);self.assertTrue(r['physical_witness'][0]['ok'])
        names={c['name']:(c['expected'],c['actual']) for c in r['checks']}
        self.assertEqual(names['1쪽 일시불(생활형정기결제)소계 원금'],(200,200))
        self.assertEqual(names['1쪽 일시불(일반)소계 원금'],(100,100))
        self.assertEqual(names['1쪽 일시불합계 원금'],(300,300))
        self.assertEqual(names['1쪽 연회비합계 원금'],(20,20))
        self.assertTrue(all(c['ok'] for c in r['checks']))
        fee=r['rows'][2];self.assertEqual((fee['type'],fee['original_amount'],fee['billed_principal'],fee['billed_amount']),('연회비',7700,0,0))
        self.assertNotIn('original_amount',fee['confirmed_blank_fields']);self.assertIsNone(fee['date']);self.assertTrue(fee['date_blank_verified'])
        self.assertTrue(all(k in fee['confirmed_blank_fields'] for k in ('card','installment','fee')))
        apply_blank_adjustment_dates(r);self.assertEqual(r['policy_date_rows'],2);self.assertEqual(fee['date'],'2032-05-14')
    def test_actual_ink_not_blank_even_if_faint_or_token_missing(self):
        for x in (.08,.14,.44):
            with self.subTest(x=x):
                d=fixture();d['pages'][0]['unrecognized_tokens']=[token('가상흔적',x,.230)]
                r=parsed(d);apply_blank_adjustment_dates(r)
                self.assertTrue(r['errors']);self.assertFalse(any(x.get('original_amount')==7700 and x.get('date_blank_verified') for x in r['rows']))
    def test_printed_original_fee_near_white_strokes_are_not_certified_blank(self):
        for x,key,brief in ((.08,'date','date'),(.14,'card','card'),(.44,'installment','installment')):
            for gray in (246,248):
                with self.subTest(lane=brief,gray=gray):
                    d=fixture();d['pages'][0]['near_white']=[(x,.23,gray)]
                    r=parsed(d);fee=r['rows'][2]
                    self.assertEqual((fee['original_amount'],fee['billed_principal']),(7700,0))
                    self.assertFalse(fee['date_blank_verified']);self.assertIsNone(fee['date_blank_evidence'])
                    self.assertIn(key,fee['field_issues']);self.assertNotIn(key,fee['confirmed_blank_fields'])
                    apply_blank_adjustment_dates(r);self.assertIsNone(fee['date']);self.assertTrue(r['errors'])
                    self.assertEqual(r['policy_date_rows'],1) # unrelated old fee unaffected
    def test_printed_original_fee_clean_near_white_and_old_fee_unchanged(self):
        d=fixture();d['pages'][0]['near_white']=[(.08,.23,253),(.14,.23,253),(.44,.23,253),(.08,.26,246)]
        r=parsed(d);self.assertEqual(r['errors'],[])
        self.assertTrue(all(x['date_blank_verified'] for x in r['rows'][-2:]))
        apply_blank_adjustment_dates(r);self.assertEqual(r['policy_date_rows'],2)
    def test_crossing_ocr_token_prevents_new_fee_card_blank_approval(self):
        d=fixture();d['pages'][0]['ocr_only_tokens']=[token('가상겹침',.112,.23,.016)]
        r=parsed(d);fee=r['rows'][2]
        self.assertFalse(fee['date_blank_verified']);self.assertIn('card',fee['field_issues'])
        self.assertNotIn('card',fee['confirmed_blank_fields']);apply_blank_adjustment_dates(r);self.assertIsNone(fee['date'])
    def test_strict_undeskewed_render_binding_rejects_changed_source(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'invented.png';raw=np.full((1000,1000),255,np.uint8);cv.imwrite(str(path),raw)
            def table(image):return SimpleNamespace(img=image,ts=[],w=1000,h=1000,cv=cv,np=np,deskew_angle=0.,_sh_source_image_path=str(path))
            empty=['',0,'',-1.]
            self.assertTrue(sh._strict_printed_fee_blank(table(raw.copy()),.5,(.05,.10),empty))
            changed=raw.copy();changed[90:95,90:95]=40;cv.imwrite(str(path),changed)
            self.assertFalse(sh._strict_printed_fee_blank(table(raw.copy()),.5,(.05,.10),empty))

    def test_printed_original_disagreement_or_zero_principal_disagreement(self):
        for bad in ((.23,'orig','7701'),(.23,'principal','1')):
            d=fixture();d['pages'][0]['bad_read']=bad;r=parsed(d);self.assertTrue(r['errors'])
            fee=r['rows'][2];self.assertFalse(fee['date_blank_verified']);self.assertIn('original_amount' if bad[1]=='orig' else 'billed_principal',fee['field_issues'])
    def test_bad_nested_total_blocks_fee_date_even_at_correct_page_total(self):
        d=fixture();p=d['pages'][0]
        for t in p['tokens']:
            if t['text']=='200' and abs((t['box'][1]+t['box'][3])/2000-.150)<.002:t['text']='201'
        r=parsed(d);self.assertEqual(len(r['rows']),4);self.assertTrue(r['errors'])
        self.assertTrue(any('일시불(생활형정기결제)소계 원금 불일치' in e for e in r['errors']))
        self.assertFalse(r['rows'][2]['date_blank_verified'])
    def test_subtotal_name_with_purchase_amount_is_not_hidden(self):
        d=fixture();d['pages'][0]['tokens']+=row([(.38,'2500')],.150)
        r=parsed(d);self.assertTrue(r['errors']);self.assertFalse(r['physical_witness'][0]['ok'])
    def test_subtotal_label_crop_disagreement_is_not_hidden(self):
        d=fixture();d['pages'][0]['bad_read']=(.150,'merchant','일반가상상점')
        r=parsed(d);self.assertTrue(r['errors']);self.assertFalse(r['physical_witness'][0]['ok'])
    def test_missing_zero_page_read_does_not_become_proven_zero(self):
        d=fixture();p=d['pages'][0];v=next(t for t in p['tokens'] if t['text']=='0' and abs((t['box'][1]+t['box'][3])/2000-.23)<.002)
        p['tokens'].remove(v);p['unrecognized_tokens']=[v]
        r=parsed(d);self.assertTrue(r['errors']);self.assertEqual(len(r['rows']),4)
        self.assertIsNone(r['rows'][2]['billed_principal']);self.assertFalse(r['rows'][2]['date_blank_verified'])
    def test_overlapping_band_beside_subtotal_is_not_dropped(self):
        d=fixture();tab=SyntheticRaster(d['pages'][0]);tab.page_number=1;tab._sh_subtotals={.15:'일시불(생활형정기결제)소계'}
        cols={'date':(.047,.112),'principal':(.469,.54),'merchant':(.166,.344),'card':(.113,.166),'orig':(.346,.408),'inst':(.412,.465)}
        events={cols['date']:[.135],cols['principal']:[.135,.150,.152],cols['merchant']:[.135,.150]}
        with patch.object(sh,'_centers',side_effect=lambda t,c,*_:events[c]):r,ids,links=sh.independent_page_witness(tab,cols,.10,.25,[.135])
        self.assertFalse(r['ok']);self.assertFalse(r['inventory_verified']);self.assertGreater(r['orphan_or_overlap'],0)
    def test_rotated_raw_roi_rejects_hidden_ink_and_unbound_render(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'invented.png';raw=np.full((1000,1000),255,np.uint8);raw[499:504,75:78]=218
            cv.imwrite(str(p),raw);angle=.7;mat=cv.getRotationMatrix2D((500,500),angle,1.)
            tab=SimpleNamespace(ts=[],img=cv.warpAffine(raw,mat,(1000,1000),flags=cv.INTER_LINEAR,borderValue=255),w=1000,h=1000,cv=cv,np=np,deskew_angle=angle,_sh_source_image_path=str(p))
            q=mat@np.array([76,501,1]);self.assertFalse(sh.raw_blank(tab,q[1]/1000,(.05,.10)))
            self.assertTrue(sh.raw_blank(tab,.35,(.05,.10)));self.assertIsNotNone(tab._sh_original_render)
            stale=SimpleNamespace(ts=[],img=np.full((1000,1000),255,np.uint8),w=1000,h=1000,cv=cv,np=np,deskew_angle=angle,_sh_source_image_path=str(p))
            self.assertFalse(sh.raw_blank(stale,.35,(.05,.10)));self.assertIsNone(stale._sh_original_render)
    def test_raw_orientation_only_when_geometry_strictly_improves_without_row_loss(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'invented.png';raw=np.full((1000,1000),255,np.uint8);raw[499:504,75:78]=40
            cv.imwrite(str(p),raw);angle=.7;mat=cv.getRotationMatrix2D((500,500),angle,1.)
            doc=dict(width=1000,height=1000,tokens=[],image_path=str(p))
            for expected,new_profile in ((True,(6,0,4,4)),(False,(5,0,4,4)),(False,(6,0,3,3)),(False,(6,0,4,3)),(False,(6,1,4,4))):
                tab=SimpleNamespace(ts=[],img=cv.warpAffine(raw,mat,(1000,1000),flags=cv.INTER_LINEAR,borderValue=255),w=1000,h=1000,cv=cv,np=np,deskew_angle=angle,_sh_source_image_path=str(p))
                with patch.object(sh,'_orientation_profile',side_effect=[new_profile,(6,1,4,4)]):chosen=sh._prefer_unwarped_table(tab,doc)
                self.assertEqual(chosen is not tab,expected)

if __name__=='__main__':unittest.main()
