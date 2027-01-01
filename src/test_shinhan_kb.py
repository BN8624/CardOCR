"""Synthetic Shinhan/KB regression tests. No private transaction fixtures."""
import unittest
from copy import deepcopy
from kb_parser import parse as kb
from shinhan_parser import parse as sh
from card_table import amount

def token(s,x,y,w=.018):
    return dict(text=s,score=.99,box=[round((x-w/2)*1000),round(y*1000-4),round((x+w/2)*1000),round(y*1000+4)])

def p(ts):
    return {'schema':1,'pages':[dict(page=1,width=1000,height=1000,tokens=ts)]}

def row(a,y):
    return [token(s,x,y) for x,s in a]

def synthetic_sh():
    ts=[token('이용기간 일시불/할부 2032. 04. 15 ~ 2032. 05. 14',.59,.035,.52),
        token('이용일자',.073,.078,.026),token('총합계',.18,.24),token('이번달내실금액',.53,.063),
        token('당사에 5월 15일까지 접수 확정된 매출전표',.36,.262,.40),token('2건',.75,.05),token('305원',.91,.05)]
    ts+=row([(.08,'32.05.01'),(.14,'본인123'),(.23,'가상연구용문구'),(.38,'600'),(.44,'3/1'),(.51,'200'),(.60,'5')],.135)
    ts+=row([(.08,'32.05.02'),(.14,'본인123'),(.23,'가상테스트카페'),(.51,'100')],.165)
    ts+=row([(.38,'2건'),(.51,'300'),(.60,'5')],.24)
    return p(ts)

def synthetic_kb(suffix='[1/1]PAGE'):
    ts=[token('일시불·할부 2032.04.20~2032.05.19',.77,.09,.35),
        token('2032년5월20일까지 접수된 매출전표 기준',.77,.104,.35),
        token('이용일',.149,.125),token('카드 이용내역',.14,.115)]
    ts+=row([(.09,'비자1234'),(.149,'0501'),(.26,'가상검사문구'),(.62,'400'),(.85,'300')],.17)
    ts+=row([(.09,'비자1234'),(.149,'0501'),(.26,'가상검사문구'),(.62,'400'),(.85,'400')],.19)
    ts+=row([(.18,'합계2건'),(.62,'800'),(.85,'700')],.24)
    ts+=[token(suffix,.86,.97)]
    return p(ts)

class Regression(unittest.TestCase):
    def assert_sh_token_only(self,r):
        # Synthetic token-only fixtures exercise field/period semantics,
        # not positive physical raster proof; missing proof must remain an error.
        self.assertEqual(r['physical_required_pages'],[1])
        self.assertFalse(r.get('physical_pages'))
        self.assertEqual(r['errors'],['1쪽 독립 원본 물리행 증거를 확인하지 못했습니다.'])
    def test_sh_positive(self):
        r=sh(synthetic_sh());self.assert_sh_token_only(r);self.assertEqual(r['rows'][0]['original_amount'],600)
        self.assertEqual(r['rows'][0]['billed_amount'],205);self.assertEqual(r['rows'][1]['original_amount'],None)
        self.assertEqual(r['rows'][0]['statement_month'],'2032-05')
    def test_outside_shinhan_window(self):
        d=synthetic_sh()
        for t in d['pages'][0]['tokens']:
            if t['text']=='32.05.02':t['text']='32.03.02'
        self.assertTrue(any('이용기간 밖' in x for x in sh(d)['errors']))
    def test_historical_installment_date(self):
        d=synthetic_sh()
        for t in d['pages'][0]['tokens']:
            if t['text']=='32.05.01':t['text']='32.03.01'
        self.assert_sh_token_only(sh(d))
    def test_unreasonably_wide_period(self):
        d=synthetic_kb()
        d['pages'][0]['tokens'][0]['text']='일시불·할부 2031.04.20~2032.05.19'
        self.assertTrue(kb(d)['errors'])
    def test_missing_date_never_zero(self):
        d=synthetic_sh();d['pages'][0]['tokens']=[t for t in d['pages'][0]['tokens'] if t['text']!='32.05.01']
        self.assertTrue(any('물리행 증거를 확인하지 못했습니다' not in e for e in sh(d)['errors']))
    def test_bad_invalid_amount(self):
        d=synthetic_sh()
        for t in d['pages'][0]['tokens']:
            if t['text']=='200':t['text']='20O'
        self.assertTrue(any('물리행 증거를 확인하지 못했습니다' not in e for e in sh(d)['errors']))
    def test_entire_duplicate_page_is_quarantined(self):
        d=synthetic_sh();second=deepcopy(d['pages'][0]);second['page']=2;d['pages'].append(second)
        r=sh(d);self.assertEqual(len(r['rows']),4);self.assertTrue(any('중복 원본' in e for e in r['errors']))
    def test_explicit_refund_zero_is_distinct(self):
        d=synthetic_sh()
        for t in d['pages'][0]['tokens']:
            if t['text']=='100':t['text']='0'
            elif t['text']=='305원':t['text']='205원'
            elif t['text']=='300':t['text']='200'
        d['pages'][0]['tokens'].extend(row([(.38,'-100'),(.65,'취소')],.165))
        r=sh(d);self.assert_sh_token_only(r);self.assertTrue(r['rows'][1]['cancel']);self.assertEqual(r['rows'][1]['billed_amount'],0)
    def test_page_totals_are_not_enough(self):
        d=synthetic_sh()
        for t in d['pages'][0]['tokens']:
            if t['text']=='305원':t['text']='306원'
        self.assertTrue(any('물리행 증거를 확인하지 못했습니다' not in e for e in sh(d)['errors']))
    def test_shinhan_upper_payment_preserves_raw_money_validation(self):
        w, suffix = chr(0x20a9), chr(0xc6d0)
        for raw in (w+'305'+suffix,'3 05'+suffix):
            with self.subTest(raw=raw):
                d=synthetic_sh()
                next(t for t in d['pages'][0]['tokens'] if t['text']=='305'+suffix)['text']=raw
                r=sh(d)
                self.assertTrue(any('\uc0c1\ub2e8 \uacb0\uc81c\uae08\uc561' in e for e in r['errors']))
                self.assertFalse(any(c.get('metric')=='billed_amount' for c in r['checks']))
                self.assertEqual(r['rows'][0]['billed_amount'],205)
        d=synthetic_sh()
        next(t for t in d['pages'][0]['tokens'] if t['text']=='305'+suffix)['text']='305 '+suffix
        self.assert_sh_token_only(sh(d))
    def test_kb_month(self):
        r=kb(synthetic_kb());self.assertEqual(r['errors'],[]);self.assertEqual(len(r['rows']),2)
        self.assertEqual(r['rows'][1]['date'],'2032-05-01')
    def test_continuation_not_complete(self):
        d=synthetic_kb('[1/2]PAGE');r=kb(d);self.assertEqual(len(r['rows']),2);self.assertTrue(r['errors'])
    def test_kb_complete_two_pages(self):
        d=synthetic_kb('[1/2]PAGE')
        p=deepcopy(d['pages'][0]);p['page']=2
        for t in p['tokens']:
            if t['text']=='[1/2]PAGE':t['text']='[2/2]PAGE'
            if t['text']=='0502':t['text']='0503'
            elif t['text']=='0501':t['text']='0502'
        d['pages'].append(p)
        r=kb(d)
        self.assertEqual(r['errors'],[])
        self.assertEqual(len(r['rows']),4)
    def test_kb_omitted_second_page(self):
        r=kb(synthetic_kb('[1/2]PAGE'))
        self.assertTrue(any('쪽수' in e for e in r['errors']))
    def test_foreign_decimal_not_integer(self):
        self.assertIsNone(amount('19.95')); self.assertEqual(amount('-1.400'),-1400)
    def test_missing_period_date_blocks(self):
        d=synthetic_kb();d['pages'][0]['tokens'][0]['text']='기간 없음'
        r=kb(d);self.assertTrue(r['errors']);self.assertIsNone(r['rows'][0]['date'])
    def test_currency_marker_only_money_not_points_or_counts(self):
        w=chr(0x20a9)
        d=synthetic_kb()
        for t in d['pages'][0]['tokens']:
            if t['text'] in ('400','300','800','700'):
                t['text']=w+t['text']
        valid=kb(d)
        self.assertEqual([x['original_amount'] for x in valid['rows']],[400,400])
        self.assertFalse(valid['errors'])
        d['pages'][0]['tokens'].extend(row([(.92,w+'1200')],.17))
        invalid=kb(d)
        self.assertIsNone(invalid['rows'][0]['points'])
        self.assertTrue(invalid['errors'])
        self.assertEqual(invalid['rows'][0]['original_amount'],400)
    def test_kb_duplicate_purchases_retained(self):
        r=kb(synthetic_kb());self.assertEqual([v['original_amount'] for v in r['rows']],[400,400])
if __name__=='__main__':unittest.main()
