"""Synthetic Samsung explicit ROI and independently witnessed row geometry."""
import copy
from pathlib import Path
import tempfile
import types
import sys
import unittest
from unittest.mock import patch
import cv2
import numpy as np
from samsung_anchor_grid import discover,discover_cancel,cancellation_hint
from samsung_grid import extract
from samsung_parser import parse,cash
from test_samsung_parser import demo,cells
from samsung_row_witness import validate_witness

def canvas(sections=('normal',),counts=(2,),cancel=False):
    im=np.full((1450,1040),255,np.uint8);left,span=53,938
    tokens=[]
    def tok(text,x,y,w=30,h=12):
        tokens.append({'text':text,'score':.99,'box':[x-w/2,y-h/2,x+w/2,y+h/2]})
    def digit(y,x,txt='123'):
        cv2.putText(im,txt,(round(x),round(y+4)),cv2.FONT_HERSHEY_SIMPLEX,.38,0,1,cv2.LINE_AA)
    for text,frac,y in [('이용일',.0245,82),('이용카드',.082,82),('이용금액',.381,82),('할부가격',.4545,82),
                        ('원금',.573,91),('수수료',.649,91),('남은금액',.716,91)]:
        tok(text,left+frac*span,y)
    cv2.line(im,(left,61),(left+span,61),0,1)
    cv2.line(im,(left,101),(left+span,101),0,1)
    y=111
    for section,n in zip(sections,counts):
        for j in range(n):
            digit(y,left+8,'12-25');digit(y,left+.546*span,'1234');digit(y,left+.17*span,'56789')
            y+=20
        tok('일시불합계' if section=='normal' else '할부합계',left+.15*span,y,75)
        digit(y,left+.546*span,'1234')
        y+=20
    y+=5;tok('이용금액합계',left+.16*span,y,80)
    digit(y,left+.546*span,'1234')
    cv2.line(im,(left,y+14),(left+span,y+14),0,1)
    # Distracting long horizontal lines and numeric-looking text far below.
    for yy in range(y+110,y+600,20):
        cv2.line(im,(left,yy),(left+span,yy),0,2)
        digit(yy+8,left+8,'12-25');digit(yy+8,left+.546*span,'9999')
    if cancel:
        title_y=y+46;tok('취소매출접수내역',left+80,title_y,130,17)
        cy=title_y+27
        for i in (0,1):
            sl=left+i*span/2;sw=span/2
            tok('이용일',sl+.055*sw,cy);tok('취소금액',sl+.93*sw,cy)
            digit(cy+20,sl+7,'12-25');digit(cy+20,sl+.85*sw,'-123')
            digit(cy+20,sl+.30*sw,'123')
        # The next section has ink, but is separated by physical whitespace.
        digit(cy+50,left+5,'999')
    return {'page':1,'width':1040,'height':1450,'tokens':tokens},im

def evidence(centers):
    return {'method':'header_total_roi_date_principal_1to1','threshold':205,
            'row_count':len(centers),'matched_centers':centers,'valid_thresholds':[205],
            'unpaired_candidates':[],'paired_conflicts':[],'different_valid_candidates':False,
            'anchor_ambiguous':False,'threshold_evidence':[
              {'threshold':v,'paired_centers':centers,'orphan_bands':[],
               'labels_ok':True,'spacing_ok':True,'valid':v==205} for v in (205,165,225)]}

def paired_numeric(rows):
    for r in rows:
        for k,v in r.items():
            if isinstance(v,dict) and cash(v.get('text','')) is not None:
                v['alt']={'text':v['text'],'score':.99}

def single(kind):
    d=demo();g=d['pages'][0]['samsung_grid'];r=g['rows']
    if kind=='normal':
        q=copy.deepcopy(r[0]);q.update(cells(original=8000,principal=8000))
        for k in ('benefit','benefit_amount'):q[k]={'text':'','ink':False,'optical_blank_verified':True}
        sub=copy.deepcopy(r[3]);sub.update(cells(principal=8000))
    else:q=copy.deepcopy(r[4]);sub=copy.deepcopy(r[5])
    total=copy.deepcopy(sub);total['group']='total';total.update(cells(merchant='이용금액합계'))
    g['rows']=[q,sub,total];g['physical_row_witness']=[{'group':kind,'physical_row_id':q['physical_row_id']}]
    g.update(layout_mode='anchored_rows',section_order=[kind],physical_separator_verified=False,
             physical_anchor_verified=True,anchor_diagnostic=evidence([110.0]),
             cancel_detected=False,cancel_verified=True,adjustment_rows=[],adjustment_witness=[])
    paired_numeric(g['rows'])
    return d

class Geometry(unittest.TestCase):
    def test_single_normal_inst_mixed_and_footer(self):
        for sections,counts in [(('normal',),(1,)),(('inst',),(2,)),(('normal','inst'),(3,2))]:
            with self.subTest(sections=sections):
                p,im=canvas(sections,counts)
                z=discover(p,im)
                self.assertEqual(z['sections'],list(sections))
                self.assertEqual(z['diagnostics']['row_count'],sum(counts))
                self.assertFalse(discover_cancel(z)['detected'])
    def test_independent_extra_or_missing_date_money_band(self):
        p,im=canvas(('normal',),(2,))
        # Extra principal-only physical band between legitimate data rows;
        # neither a visually inferred row count nor totals may hide this.
        im[101:120,565:630]=255
        q=discover(p,im)
        self.assertTrue(q['diagnostics']['anchor_ambiguous'])
        self.assertTrue(q['diagnostics']['unpaired_candidates'])
    def test_threshold_orphans_cannot_disappear_when_weaker_threshold_selected(self):
        for tone in (179,190,204):
            for lane in ('date','principal'):
                with self.subTest(tone=tone,lane=lane):
                    p,im=canvas(('normal',),(2,))
                    cut=141;gap=23
                    im=np.vstack([im[:cut],np.full((gap,im.shape[1]),255,np.uint8),im[cut:]])[:im.shape[0]]
                    for t in p['tokens']:
                        if t['box'][1]>=cut:t['box'][1]+=gap;t['box'][3]+=gap
                    cv2.putText(im,'12-26' if lane=='date' else '1234',(61 if lane=='date' else 565,155),
                                cv2.FONT_HERSHEY_SIMPLEX,.45,tone,1,cv2.LINE_AA)
                    z=discover(p,im)
                    self.assertEqual(z['diagnostics']['row_count'],2)
                    self.assertTrue(z['diagnostics']['anchor_ambiguous'],z['diagnostics'])
                    self.assertTrue(any(v['lane']==lane for v in z['diagnostics']['unpaired_candidates']))
    def test_ambiguous_grand_total(self):
        p,im=canvas()
        t=next(x for x in p['tokens'] if x['text']=='이용금액합계')
        dup=copy.deepcopy(t);dup['box'][1]+=17;dup['box'][3]+=17;p['tokens'].append(dup)
        with self.assertRaises(ValueError):discover(p,im)
    def test_cancellation_separate_two_halves(self):
        p,im=canvas(('inst',),(2,),cancel=True)
        z=discover(p,im);c=discover_cancel(z)
        self.assertEqual(z['diagnostics']['row_count'],2)
        self.assertTrue(c['detected']);self.assertTrue(c['verified'],c);self.assertEqual(len(c['rows']),2)
    def test_cancellation_column_headers_without_title_are_not_silent(self):
        p,im=canvas(('inst',),(2,),cancel=True)
        p['tokens']=[t for t in p['tokens'] if t['text']!='취소매출접수내역']
        c=discover_cancel(discover(p,im))
        self.assertTrue(c['detected']);self.assertFalse(c['verified'])
        self.assertTrue(cancellation_hint(p))
    def test_image_extract_retains_rows_when_ocr_unreadable(self):
        p,im=canvas(('normal',),(2,))
        with tempfile.TemporaryDirectory() as t:
            f=Path(t)/'synthetic.png';cv2.imwrite(str(f),im);p['image_path']=str(f)
            with patch.dict(sys.modules,{'ocr_worker':types.SimpleNamespace(recognize_crops=lambda _e,z:[('',0)]*len(z))}):
                g=extract(p,None)
            self.assertEqual(g['layout_mode'],'anchored_rows')
            self.assertFalse(g['physical_separator_verified']);self.assertTrue(g['physical_anchor_verified'])
            self.assertTrue(validate_witness(g))
            self.assertEqual(len(g['physical_row_witness']),2);self.assertEqual(g['section_order'],['normal'])
            p['samsung_grid']=g
            r=parse({'pages':[p]})
            self.assertEqual(len(r['rows']),2);self.assertTrue(r['errors'])

    def test_legacy_dot_witness_priority_and_conflicting_orphan(self):
        p,im=canvas(('normal','inst'),(2,2))
        z=discover(p,im)
        legacy=(z['full'],z['box'],z['a'],z['b'],z['groups'],z['slope'])
        with tempfile.TemporaryDirectory() as t:
            f=Path(t)/'synthetic.png';cv2.imwrite(str(f),im);p['image_path']=str(f)
            for conflict in (False,True):
                candidate=copy.copy(z);candidate['diagnostics']=copy.deepcopy(z['diagnostics'])
                if conflict:candidate['diagnostics']['unpaired_candidates']=[{'threshold':205,'lane':'date','center':z['groups'][0][1][1]-1}]
                with patch.dict(sys.modules,{'ocr_worker':types.SimpleNamespace(recognize_crops=lambda _e,z:[('',0)]*len(z))}),patch('samsung_grid.rectified',return_value=legacy),patch('samsung_row_witness.separator_positions',return_value={'normal':{'match':True},'inst':{'match':True}}),patch('samsung_anchor_grid.discover',return_value=candidate):
                    q=extract(p,None)
                self.assertTrue(q['physical_separator_verified'])
                self.assertNotEqual(q.get('layout_mode'),'anchored_rows')
                self.assertEqual(bool(q.get('layout_review_errors')),conflict)

class Parser(unittest.TestCase):
    def test_single_sections_retain_independent_printed_checks(self):
        for k in ('normal','inst'):
            r=parse(single(k));self.assertTrue(r['errors'])
            self.assertTrue(any('실제 판독 검증 전 검토용' in e for e in r['errors']))
            self.assertEqual(len(r['rows']),1);self.assertTrue(all(c['ok'] for c in r['checks']))
            self.assertEqual(len(r['physical_pages'][0]['row_ids']),1)
            self.assertNotIn('inst_total' if k=='normal' else 'normal_total',' '.join(c['name'] for c in r['checks']))
    def test_wrong_scope_and_amount_fail(self):
        d=single('normal');v=d['pages'][0]['samsung_grid']['rows'][-1]['principal'];v['text']='8001';v['alt']['text']='8001'
        self.assertTrue(parse(d)['errors'])
        d=single('normal');d['pages'][0]['samsung_grid']['section_order']=['inst']
        self.assertTrue(parse(d)['errors'])
    def test_flex_conflicting_numeric_not_score_guessed(self):
        d=single('inst');d['pages'][0]['samsung_grid']['rows'][0]['principal']['alt']={'text':'3001','score':.99}
        r=parse(d);self.assertTrue(r['errors']);self.assertIsNone(r['rows'][0]['billed_principal'])
    def test_legacy_normal_unmodified(self):
        r=parse(demo());self.assertFalse(r['errors']);self.assertTrue(all(c['ok'] for c in r['checks']))
    def test_anchored_never_reuses_dot_flag_or_missing_diagnostics(self):
        for change in ('flag','diag'):
            d=single('inst');g=d['pages'][0]['samsung_grid']
            if change=='flag':g['physical_separator_verified']=True
            else:g.pop('anchor_diagnostic')
            self.assertFalse(validate_witness(g));self.assertEqual(parse(d)['physical_pages'],[])
    def test_offsetting_single_reads_and_low_confidence_never_approve_amounts(self):
        d=single('normal');g=d['pages'][0]['samsung_grid'];row,sub,total=g['rows']
        dup=copy.deepcopy(row);dup['physical_row_id']='synthetic-second'
        g['rows']=[row,dup,sub,total]
        g['physical_row_witness'].append({'physical_row_id':'synthetic-second','group':'normal'})
        g['anchor_diagnostic']=evidence([110.0,130.0])
        for v,amt in ((row,8001),(dup,7999)):
            for k in ('original','principal'):
                v[k]={'text':str(amt),'score':.99}
        for v in (sub,total):v['principal']={'text':'16000','score':.99,'alt':{'text':'16000','score':.99}}
        r=parse(d);self.assertEqual(len(r['rows']),2)
        self.assertTrue(all(v['original_amount'] is None and v['billed_principal'] is None for v in r['rows']))
        self.assertTrue(r['errors']);self.assertTrue(any(not c['ok'] for c in r['checks']))
        d=single('inst');d['pages'][0]['samsung_grid']['rows'][0]['principal']['alt']['score']=.2
        self.assertIsNone(parse(d)['rows'][0]['billed_principal'])
    def test_anchored_conflicting_zero_sign_not_confirmed(self):
        d=single('inst');r=d['pages'][0]['samsung_grid']['rows'][0]
        r['fee']={'text':'-0','score':.99,'alt':{'text':'0','score':.99}}
        t=parse(d)['rows'][0]
        self.assertIsNone(t['fee']);self.assertIsNone(t['billed_amount'])

    def test_flex_boundary_ink_never_confirms_amount(self):
        d=single('inst');d['pages'][0]['samsung_grid']['rows'][0]['principal']['edge_ink']=True
        r=parse(d);self.assertIsNone(r['rows'][0]['billed_principal']);self.assertTrue(r['errors'])
    def test_adjustment_is_not_billing_and_no_fake_total(self):
        d=single('inst');g=d['pages'][0]['samsung_grid']
        a=dict(group='cancel',physical_row_id='synthetic-cancel',**cells(date='2031-12-25',card='가상사용자',merchant='가상가맹점',product='일시불',process_amount='-123'))
        paired_numeric([a])
        g.update(cancel_detected=True,cancel_verified=True,adjustment_rows=[a],adjustment_witness=['synthetic-cancel'])
        r=parse(d);self.assertTrue(r['errors']);self.assertEqual(len(r['rows']),1)
        self.assertEqual(len(r['adjustments']),1);self.assertEqual(r['adjustments'][0]['process_amount'],-123)
        self.assertEqual(r['physical_pages'][0]['adjustment_row_ids'],['synthetic-cancel'])
        self.assertTrue(all(c['ok'] for c in r['checks']))
        self.assertFalse(any(c.get('metric','').startswith('adjustment') for c in r['checks']))
        g['adjustment_witness']=[];r=parse(d)
        self.assertEqual(r['physical_pages'],[]);self.assertTrue(r['errors'])
if __name__=='__main__':unittest.main()
