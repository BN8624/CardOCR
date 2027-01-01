"""Synthetic policy evidence only. No customer files or inferred dates."""
import unittest,tempfile
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from PIL import Image
import shinhan_parser as sh
from card_table import page_tokens
from test_shinhan_kb import synthetic_sh,token
from test_shinhan_fee import fake_fees
class Evidence(unittest.TestCase):
    def test_period_label_position_and_scope(self):
        d=synthetic_sh();r=sh.parse(d)
        self.assertTrue(all(x['statement_scope']=='p1' for x in r['rows']))
        self.assertTrue(all(x['period_end']=='2032-05-14' and x['period_end_source']=='printed_installment_window' for x in r['rows']))
        self.assertTrue(all(x['date_source']=='printed' and x['date_role']=='usage' for x in r['rows']))
    def test_wrong_product_dates_not_period(self):
        d=synthetic_sh()
        d['pages'][0]['tokens'][0]['text']='단기카드대출 2032. 04. 15 ~ 2032. 05. 14'
        self.assertIsNone(sh.labelled_purchase_window(page_tokens(d['pages'][0])))
    def test_conflicting_labelled_periods(self):
        d=synthetic_sh()
        d['pages'][0]['tokens'].append(token('일시불/할부 2032. 05. 15 ~ 2032. 06. 14',.30,.060,.30))
        self.assertTrue(sh.labelled_purchase_state(page_tokens(d['pages'][0]))[1])
        self.assertTrue(sh.parse(d)['errors'])
    def test_fee_eligible_not_verified_from_tokens(self):
        r=sh.parse(fake_fees())
        fees=r['rows'][-2:]
        self.assertTrue(all(x['date_blank_eligible'] for x in fees))
        self.assertTrue(all(not x['date_blank_verified'] and not x['statement_card_verified'] and x['date'] is None for x in fees))
    def test_bad_section_total_revokes_eligibility(self):
        d=fake_fees()
        for t in d['pages'][0]['tokens']:
            if t['text']=='30':t['text']='31'
        r=sh.parse(d)
        self.assertTrue(r['errors'])
        self.assertFalse(any(x['date_blank_eligible'] for x in r['rows']))
    def test_labelled_year_boundary(self):
        d=synthetic_sh()
        d['pages'][0]['tokens'][0]['text']='일시불/할부 2031. 12. 15 ~ 2032. 01. 14'
        self.assertEqual(sh.labelled_purchase_window(page_tokens(d['pages'][0])),('2031-12-15','2032-01-14'))
    def test_adjacent_other_product_no_contamination(self):
        d=synthetic_sh()
        d['pages'][0]['tokens'][0]['text']='일시불/할부 2032.04.15~2032.05.14 단기카드대출 2032.03.01~2032.04.01'
        self.assertEqual(sh.labelled_purchase_window(page_tokens(d['pages'][0])),('2032-04-15','2032-05-14'))
    def test_ordinary_date_failure_never_eligible(self):
        d=synthetic_sh()
        for t in d['pages'][0]['tokens']:
            if t['text']=='32.05.02':t['text']='32.03.02'
        r=sh.parse(d)
        self.assertTrue(any('이용기간 밖' in e for e in r['errors']))
        self.assertIsNone(r['rows'][1]['date_source'])
        self.assertFalse(r['rows'][1]['date_blank_eligible'])
    def test_page_scope_and_cards_do_not_merge(self):
        d=synthetic_sh();p2=synthetic_sh()['pages'][0];p2['page']=2
        for t in p2['tokens']:
            if t['text']=='본인123':t['text']='가족456'
        d['pages'].append(p2)
        r=sh.parse(d)
        self.assertEqual({x['statement_scope'] for x in r['rows']},{'p1','p2'})
        self.assertFalse(any(x['statement_card_verified'] for x in r['rows']))
    def test_visible_blank_ancillary_only(self):
        from unittest.mock import patch
        from fee_date_policy import apply_blank_adjustment_dates
        from card_table import Table,source_val
        class SyntheticRaster(Table):
            def __init__(self,p):
                super().__init__(p)
                self.img=np.full((1000,1000),255,dtype=np.uint8)
                self.h=self.w=1000
                self.deskew_angle=0
                if p.get('faint'):
                    # Faint ink survives raster; no OCR date token.
                    self.img[228:232,65:70]=225
                if p.get('ordinary_faint'):
                    # Near-white date marks in an ordinary transaction must
                    # never become eligible even if the OCR saw no date.
                    self.img[134:137,65:72]=250
                if p.get('ordinary_optional_ink'):
                    self.img[163:167,590:595]=190
                self.ink=np.zeros_like(self.img)
            def centers(self,*args):
                saved=self.img;self.img=None
                try:return super().centers(*args)
                finally:self.img=saved
            def cells(self,ys,cols,dy):
                # Synthetic, known exact independent reading pair.
                return [{k:[s,q,s,q] if s else ['',0,'',-1.]
                         for k,c in cols.items() for s,q in [source_val(self.ts,y,*c,dy)]} for y in ys]
        with patch.object(sh,'Table',SyntheticRaster), patch.object(sh,'native_date_blank_verified',return_value=False):
            r=sh.parse(fake_fees());self.assertFalse(r['errors'])
            fee=r['rows'][-2:]
            self.assertTrue(all(x['date_blank_verified'] and x['date_blank_evidence']=='explicit_ancillary_section_visible_blank' for x in fee))
            apply_blank_adjustment_dates(r)
            self.assertEqual(sum(x['date_source']=='policy_period_end' for x in r['rows']),2)
            self.assertTrue(all(x['date']=='2032-05-14' for x in fee))
            self.assertTrue(all(x['date_source']=='printed' for x in r['rows'][:2]))
            # A different ordinary row's unknown optional fee blocks global
            # confirmed totals but is not the ancillary row's date evidence.
            d=fake_fees();d['pages'][0]['ordinary_optional_ink']=True
            review=sh.parse(d);apply_blank_adjustment_dates(review)
            self.assertTrue(review['errors'])
            self.assertIn('fee',review['rows'][1]['field_issues'])
            self.assertEqual(sum(x.get('date_source')=='policy_period_end' for x in review['rows']),2)
            self.assertTrue(any(c['actual'] is None for c in review['checks']))

            d=fake_fees();d['pages'][0]['faint']=True
            bad=sh.parse(d);apply_blank_adjustment_dates(bad)
            self.assertTrue(bad['errors'])
            self.assertFalse(any(x.get('date_source')=='policy_period_end' for x in bad['rows']))
            ordinary=synthetic_sh()
            ordinary['pages'][0]['ordinary_faint']=True
            ordinary['pages'][0]['tokens']=[v for v in ordinary['pages'][0]['tokens'] if v['text']!='32.05.01']
            r=sh.parse(ordinary);apply_blank_adjustment_dates(r)
            self.assertTrue(r['errors'])
            self.assertFalse(any(x.get('date_blank_eligible') or x.get('date_source')=='policy_period_end' for x in r['rows']))
    def test_native_blank_requires_source_and_no_deskew(self):
        tab=SimpleNamespace(ts=[],img=np.full((1000,1000),255,dtype=np.uint8),h=1000,w=1000,deskew_angle=0.)
        self.assertFalse(sh.native_date_blank_verified({}, {'page':1},tab,.1,(.05,.15)))
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'synthetic.pdf'
            Image.new('RGB',(1000,1000),'white').save(f,'PDF',resolution=72)
            doc={'_source_pdf':str(f),'pages':[{}],'dpi':72}
            self.assertTrue(sh.native_date_blank_verified(doc,{'page':1,'width':1000,'height':1000},tab,.1,(.05,.15)))
            tab.deskew_angle=.1
            self.assertFalse(sh.native_date_blank_verified(doc,{'page':1,'width':1000,'height':1000},tab,.1,(.05,.15)))
class ReviewDateCandidate(unittest.TestCase):
    def test_numeric_component_agreement_only(self):
        good=[('25,09.30','25,09.30','09/30'),('25.09.10','25.09,10','09/10'),
              ('24.12.25','24.12:25','12/25'),('2024-02-29','24.02.29','02/29'),
              ('2/29','02.29','02/29')]
        for a,b,want in good:
            with self.subTest(a=a,b=b):
                self.assertEqual(sh._review_mmdd_candidate([a,.95,b,.97]),want)
        bad=[('25.11,.04','25.11.04'),('25.0O.10','25.00.10'),
             ('25.09.1O','25.09.10'),('25.09.10','25.09.11'),
             ('25.09.10','26.09.10'),('25.09.10','09.10'),
             ('25.02.29','25.02.29'),('13/01','13/01'),('0/01','0/01'),
             ('25.04.31','25.04.31'),('25.0 9.10','25.09.10'),
             ('25.０９.10','25.09.10'),('25.09.10 extra','25.09.10'),
             ('25.09.10.','25.09.10'),('25.09.10',''),
             ('\t25.09.10','25.09.10'),('25.09.10\n','25.09.10'),
             ('25.09.10\x00','25.09.10'),('25.09.10\u200b','25.09.10')]
        for a,b in bad:
            with self.subTest(a=a,b=b):
                self.assertIsNone(sh._review_mmdd_candidate([a,.95,b,.97]))
        for q in (.899,float('nan'),float('inf'),1.01,-1,True,False):
            self.assertIsNone(sh._review_mmdd_candidate(['25.09.10',q,'25.09.10',.99]))

    def test_review_hint_does_not_change_gate_or_values(self):
        from unittest.mock import patch
        from copy import deepcopy
        from card_table import Table
        from fee_date_policy import apply_blank_adjustment_dates
        class DateCells(Table):
            def cells(self,ys,cols,dy):
                out=super().cells(ys,cols,dy)
                for row in out:
                    if row.get('date',[''])[0]=='32.05.01':
                        row['date']=['32.05,01',.96,'32.05.01',.98]
                return out
        witness=({'inventory_verified':True,'ok':True},['p1:r1','p1:r2'],['p1:r1','p1:r2'])
        with patch.object(sh,'Table',DateCells),patch.object(sh,'independent_page_witness',return_value=witness):
            with patch.object(sh,'_review_mmdd_candidate',return_value=None):
                old=sh.parse(synthetic_sh());apply_blank_adjustment_dates(old)
            new=sh.parse(synthetic_sh());apply_blank_adjustment_dates(new)
            hint=new['rows'][0]['field_issues']['date'][-1]
            self.assertIn('05/01',hint)
            self.assertNotIn('2032',hint)
            self.assertFalse(new['rows'][0]['date_blank_eligible'])
            self.assertFalse(new['rows'][0]['date_blank_verified'])
            self.assertIsNone(new['rows'][0]['date_source'])
            new['rows'][0]['field_issues']['date'].pop()
            self.assertEqual(new,old)
        with patch.object(sh,'Table',DateCells),patch.object(sh,'independent_page_witness',return_value=None):
            no_id=sh.parse(synthetic_sh())
            self.assertFalse(any('05/01' in z for z in no_id['rows'][0]['field_issues']['date']))

    def test_core_no_normal_and_review_date_blank(self):
        from test_audit7_core_entry import CORE,fixture,run_core
        import zipfile,json,xml.etree.ElementTree as ET
        if not CORE.is_file():self.skipTest('Rust CLI not built')
        z=fixture('SHINHAN')
        row=z['rows'][0]
        row['date_source']=None;row['date_role']=None
        row['field_issues']={'date':['unresolved',f'review candidate {sh._review_mmdd_candidate(["32.05,03",.96,"32.05.03",.98])}']}
        with tempfile.TemporaryDirectory() as td:
            rc,s,o=run_core(CORE,z,Path(td),'date_normal')
            self.assertEqual(rc,2);self.assertFalse(o.exists())
            rc,s,o=run_core(CORE,z,Path(td),'date_review',review=True)
            self.assertEqual(rc,2);self.assertTrue(s['review_saved'])
            self.assertIn('review candidate 05/03',json.dumps(s,ensure_ascii=False))
            with zipfile.ZipFile(s['output']) as f:
                root=ET.fromstring(f.read('xl/worksheets/sheet1.xml'))
                ns={'x':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
                c=root.find('.//x:c[@r="C2"]',ns)
                self.assertTrue(c is None or (c.find('x:v',ns) is None and c.find('x:is',ns) is None))
                self.assertTrue(any(b'review candidate 05/03' in f.read(n) for n in f.namelist() if n.endswith('.xml')))
if __name__=='__main__':unittest.main()
