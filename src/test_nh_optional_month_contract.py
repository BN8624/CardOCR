"""NH optional billing-month contract. Synthetic parser + actual Rust CLI only."""
import copy,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
import cv2,numpy as np
from test_nh_parser import fixture,token
from dispatch import parse_document
from test_audit7_core_entry import CORE,run_core
from test_audit6_core_entry import cells

def replace(d,p,old,new):
    hits=[x for x in d['pages'][p]['tokens'] if old in x['text']]
    assert len(hits)==1,(old,len(hits))
    hits[0]['text']=new

def remove_payment(d):
    d['pages'][0]['tokens']=[x for x in d['pages'][0]['tokens'] if '결제일' not in x['text']]

class NHOptionalMonth(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.folder=Path(self.temp.name)
        im=np.full((1000,1000),255,np.uint8)
        # Independent physical ink locations; not parsed transaction values.
        for y in (120,160):
            im[y-4:y+4,66:84]=0;im[y-4:y+4,630:649]=0
        self.image=self.folder/'rows.png'
        self.assertTrue(cv2.imwrite(str(self.image),im))
    def tearDown(self):
        self.temp.cleanup()
    def sample(self,month=3):
        d=fixture(month);replace(d,1,f'{month:02}/03',f'2032-{month:02}-03')
        d['pages'][1].update(image_path=str(self.image),source='ocr')
        return d
    def parse(self,d,mode=None):
        def measure(pg,info,bounds,top,end,engine):
            rr=[{k:(c[k],.99) for k in ('merchant','day','original','principal','fee')} for _,_,c in info]
            if mode=='different_date':rr[0]['day']=('2032-02-02',.99)
            if mode=='different_principal':rr[0]['principal']=('91',.99)
            return dict(readings=rr,printed_rows=len(info),centers=[y for y,_,_ in info])
        with patch.dict(sys.modules,{'nh_refine':types.SimpleNamespace(measure=measure),'ocr_worker':types.SimpleNamespace(make_engine=lambda _:None)}):
            return parse_document(d,issuer='NH')
    def accept(self,r,stem):
        self.assertFalse(r['errors'],r['errors'])
        self.assertTrue(all(c['ok'] for c in r['checks']))
        rc,s,out=run_core(CORE,r,self.folder,stem)
        self.assertEqual(rc,0,s);self.assertTrue(out.exists())
        return cells(out)
    def reject(self,r,stem):
        self.assertTrue(r['errors'],r)
        rc,s,out=run_core(CORE,r,self.folder,stem)
        self.assertEqual(rc,2,s);self.assertFalse(out.exists())
    def blank_j(self,c,rows=2):
        for i in range(2,2+rows):self.assertIsNone(c.get(f'J{i}',(None,None))[0])
    def test_no_explicit_title_year_with_payment(self):
        r=self.parse(self.sample());self.blank_j(self.accept(r,'payment_scope'))
        self.assertTrue(all(z['printed_statement_month'] is None and z['payment_month']=='2032-03' for z in r['rows']))
    def test_entire_title_month_absent_with_payment(self):
        d=self.sample();replace(d,0,'이용대금명세서','이용대금명세서')
        r=self.parse(d);self.blank_j(self.accept(r,'no_title_month'))
        self.assertTrue(all(z['statement_month_basis']=='payment_date' and z['statement_month']=='2032-03' for z in r['rows']))
    def test_all_month_claims_absent_transaction_dates_and_cover_totals_valid(self):
        for partial in (False,True):
            d=self.sample();replace(d,0,'이용대금명세서','이용대금명세서');remove_payment(d)
            if partial:replace(d,1,'2032-03-03','03/03')
            r=self.parse(d);self.blank_j(self.accept(r,f'all_month_absent_{partial}'))
            self.assertEqual([z['date'] for z in r['rows']],['2032-02-01','2032-03-03'])
            self.assertTrue(all(z['statement_month'] is None and z['printed_statement_month'] is None for z in r['rows']))
            self.assertTrue(all(c['statement_scope']==r['rows'][0]['statement_scope'] for c in r['checks'] if c.get('metric') in ('billed_principal','fee','billed_amount')))
    def test_multiple_monthless_cover_scopes_not_merged(self):
        a=self.sample(3);b=self.sample(4)
        for d in (a,b):replace(d,0,'이용대금명세서','이용대금명세서');remove_payment(d)
        b['pages'][0]['page']=3;b['pages'][1]['page']=4
        replace(b,0,'94원','194원')
        for t in b['pages'][1]['tokens']:
            if t['text']=='90':t['text']='190'
            elif t['text']=='85':t['text']='185'
        a['pages']+=b['pages'];r=self.parse(a);c=self.accept(r,'separate_scopes');self.blank_j(c,4)
        self.assertEqual(len({z['statement_scope'] for z in r['rows']}),2)
        self.assertEqual([c[f'L{i}'][0] for i in range(2,6)],['90','-5','190','-5'])
    def test_explicit_title_kept_even_when_payment_absent(self):
        d=self.sample();replace(d,0,'이용대금명세서','2032년 3월 이용대금명세서');remove_payment(d)
        r=self.parse(d);c=self.accept(r,'printed_only')
        self.assertEqual(c['J2'][0],'2032-03')
    def test_partial_title_without_payment_neither_infer_nor_discard(self):
        d=self.sample();remove_payment(d);r=self.parse(d);self.blank_j(self.accept(r,'partial_only'))
        d=self.sample();remove_payment(d);replace(d,0,'이용대금명세서','5월 이용대금명세서')
        self.reject(self.parse(d),'partial_month_conflicts_usage_period')
    def test_legitimate_month_roles_distinct(self):
        d=self.sample();replace(d,1,'이용기간','이용기간 2032.02.01 ~ 2032.02.28');replace(d,1,'2032-03-03','2032-02-03')
        r=self.parse(d);c=self.accept(r,'roles');self.blank_j(c)
        self.assertIn('2032-03',c['I2'][0]);self.assertIn('2032-02',c['I2'][0])
    def test_conflicting_title_claims_not_demoted_to_missing(self):
        for j,other in enumerate(('2031년 3월 이용대금명세서','4월 이용대금명세서','2032년 4월 이용대금명세서')):
            d=self.sample();replace(d,0,'이용대금명세서','2032년 3월 이용대금명세서')
            d['pages'][0]['tokens'].append(token(other,.65,.08,.2))
            r=self.parse(d);self.reject(r,f'multiple_titles_{j}')
            self.assertTrue(all('statement_month' in z['field_issues'] for z in r['rows']))
    def test_wrong_title_or_payment_calendar_is_not_absence(self):
        for j,title in enumerate(('2032년 3월 32일 이용대금명세서','2032년 3월 15일 이용대금명세서','2032년 13월 이용대금명세서','20O2년 3월 이용대금명세서')):
            d=self.sample();replace(d,0,'이용대금명세서',title);self.reject(self.parse(d),f'malformed_title_{j}')
        for j,value in enumerate(('결제일 2032년 3월 32일','결제일:2032년3월','결제일 O032년3월19일','결제일XXXX')):
            d=self.sample();replace(d,0,'결제일',value);self.reject(self.parse(d),f'malformed_payment_{j}')
    def test_explanatory_payment_prose_not_a_second_date(self):
        d=self.sample();d['pages'][0]['tokens'].append(token('결제일에 잔액을 확인하세요',.4,.80,.17))
        self.blank_j(self.accept(self.parse(d),'payment_notice'))
    def test_month_absent_never_permits_invalid_dates_or_amounts(self):
        for key,old,new in [('bad_transaction_date','2032-02-01','2031-02-29'),('bad_amount','360','36O'),('bad_period','이용기간','이용기간 2032.02.30~2032.03.06'),('reverse_period','이용기간','이용기간 2032.03.06~2032.02.01')]:
            d=self.sample();replace(d,0,'이용대금명세서','이용대금명세서');remove_payment(d);replace(d,1,old,new)
            self.reject(self.parse(d),key)
        for mode in ('different_date','different_principal'):
            d=self.sample();replace(d,0,'이용대금명세서','이용대금명세서');remove_payment(d)
            self.reject(self.parse(d,mode),mode)
    def test_cash_period_is_not_purchase_date_source(self):
        d=self.sample();replace(d,0,'이용대금명세서','이용대금명세서');remove_payment(d);replace(d,1,'2032-03-03','03/03')
        replace(d,1,'이용기간','이용기간 [단기카드대출(현금서비스)] 2032.02.07~2032.03.06')
        self.reject(self.parse(d),'cash_only')
    def test_cash_secondary_role_does_not_conflict_main_period(self):
        d=self.sample();replace(d,1,'이용기간','이용기간 [일시불/할부] 2032.02.07~2032.03.06 [단기카드대출(현금서비스)] 2032.01.01~2032.01.31')
        r=self.parse(d);self.blank_j(self.accept(r,'main_plus_cash'))

if __name__=='__main__':unittest.main()
