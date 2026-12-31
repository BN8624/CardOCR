"""Shinhan optional printed billing month: synthetic only.

Missing metadata must never block independently proven rows/period/controls.
Malformed or mutually contradictory *printed* claims remain review evidence.
"""
import unittest
from unittest.mock import patch
import numpy as np
import shinhan_parser as sh
from card_table import page_tokens,cluster,source_val
from test_shinhan_kb import synthetic_sh,token
from test_shinhan_fee import fake_fees

PHYSICAL_ONLY=['1쪽 독립 원본 물리행 증거를 확인하지 못했습니다.']

def ordinary(labels=(),*,cutoff=True):
    d=synthetic_sh()
    if not cutoff:
        d['pages'][0]['tokens']=[t for t in d['pages'][0]['tokens'] if '접수' not in t['text']]
    # Explicit 0 makes this synthetic date/month case independent of whether
    # the actual raster can prove an otherwise optional fee is blank.
    d['pages'][0]['tokens'].append(token('0',.60,.165))
    for i,x in enumerate(labels):
        t=token(x,.23,.017+i*.012,.2) if isinstance(x,str) else x
        d['pages'][0]['tokens'].append(t)
    return d

class SyntheticTable:
    """In-process synthetic crop reads/blank ROI evidence.

    All text/row coordinates are independently supplied by this invented
    fixture, not recognized from user input. The real parser executes all
    ordinary section/count/amount joins and scope gates.
    """
    def __init__(self,p):
        self.ts=page_tokens(p);self.h=p['height'];self.w=p['width']
        self.img=np.full((self.h,self.w),255,np.uint8);self.deskew_angle=0
    def centers(self,lo,hi,top,bottom,dy):
        return cluster([z['y'] for z in self.ts if lo<z['x']<hi and top<z['y']<bottom],dy*1.2)
    def cells(self,ys,cols,dy):
        return [{k:[v,s,v,s] for k,(lo,hi) in cols.items()
                 for v,s in [source_val(self.ts,y,lo,hi,dy)]} for y in ys]

def annual(*,cutoff=True,labels=()):
    d=fake_fees()
    if not cutoff:
        d['pages'][0]['tokens']=[t for t in d['pages'][0]['tokens'] if '접수' not in t['text']]
    for i,x in enumerate(labels):
        d['pages'][0]['tokens'].append(token(x,.22,.017+i*.012,.2))
    with patch.object(sh,'Table',SyntheticTable):
        return sh.parse(d)

class OptionalMonth(unittest.TestCase):
    def test_no_printed_bill_month_or_cutoff_not_error(self):
        a=sh.parse(ordinary());b=sh.parse(ordinary(cutoff=False))
        self.assertEqual(b['errors'],PHYSICAL_ONLY)
        self.assertEqual(a['checks'],b['checks'])
        for x,y in zip(a['rows'],b['rows']):
            self.assertIsNone(y['statement_month'])
            self.assertIsNone(y['printed_statement_month'])
            self.assertNotIn('statement_month',y['field_issues'])
            for k in ('date','merchant','billed_principal','fee','billed_amount','original_amount'):
                self.assertEqual(x[k],y[k])
    def test_annual_fee_verified_by_source_period_when_month_absent(self):
        a,b=annual(),annual(cutoff=False)
        self.assertEqual(a['errors'],[]);self.assertEqual(b['errors'],[])
        self.assertEqual(a['checks'],b['checks'])
        self.assertTrue(all(c['ok'] for c in b['checks']))
        for x in b['rows'][-2:]:
            self.assertEqual(x['type'],'연회비')
            self.assertIsNone(x['statement_month'])
            self.assertTrue(x['date_blank_eligible']);self.assertTrue(x['date_blank_verified'])
            self.assertEqual(x['period_end'],'2032-05-14')
            self.assertEqual(x['period_end_source'],'printed_installment_window')
            self.assertNotIn('date',x['field_issues'])
    def test_malformed_printed_month_is_not_optional_absence(self):
        for label in (
            '명세월2032.13','청구월2032-00','명세월2032.1O','청구월2032-051',
            '2032년13월명세서','2032-1O 청구월','2032.05.14 명세서',
            '명세월2032.05.XX','2032.05.XX 명세서','명세월2032년5월14일',
        ):
            with self.subTest(label=label):
                r=sh.parse(ordinary([label]))
                self.assertTrue(any('명세월 인쇄 근거 상충' in e for e in r['errors']))
                self.assertTrue(all('statement_month' in row['field_issues'] for row in r['rows']))
    def test_same_repeated_month_valid_distinct_repeated_conflict(self):
        a=sh.parse(ordinary(['청구월2032.05','명세월2032년5월']))
        self.assertEqual(a['errors'],PHYSICAL_ONLY)
        self.assertTrue(all(r['printed_statement_month']=='2032-05' for r in a['rows']))
        b=sh.parse(ordinary(['청구월2032.05','명세월2032년6월']))
        self.assertTrue(any('명세월 인쇄 근거 상충' in e for e in b['errors']))
        self.assertTrue(all('statement_month' in r['field_issues'] for r in b['rows']))
    def test_missing_month_not_borrowed_and_distinct_payment_role(self):
        pay=token('결제일2032.06.01',.75,.10,.20)
        adjacent=token('명세서',.90,.10,.04)
        r=sh.parse(ordinary([pay,adjacent],cutoff=False))
        self.assertEqual(r['errors'],PHYSICAL_ONLY)
        self.assertTrue(all(x['statement_month'] is None and x['payment_month']=='2032-06'
                            and x['printed_statement_month'] is None for x in r['rows']))
    def test_low_confidence_not_proof_of_malformed_source(self):
        t=token('명세월2032.13',.22,.018,.2);t['score']=.40
        r=sh.parse(ordinary([t],cutoff=False))
        self.assertEqual(r['errors'],PHYSICAL_ONLY)
        self.assertTrue(all(x['statement_month'] is None and 'statement_month' not in x['field_issues'] for x in r['rows']))
    def test_conflicting_evidence_still_blocks_annual_fee_date_proof(self):
        for labels in (('청구월2032.05','명세월2032.06'),('명세월2032.13',)):
            with self.subTest(labels=labels):
                r=annual(cutoff=False,labels=labels)
                self.assertTrue(r['errors'])
                self.assertTrue(all(not x.get('date_blank_verified') and 'date' in x['field_issues']
                                    for x in r['rows'][-2:]))
    def test_unparsed_explicit_month_fields_are_not_absent(self):
        # Independent audit #16: every case has complete row/count/amount
        # evidence. The explicit malformed claim alone must prevent approval.
        from fee_date_policy import apply_blank_adjustment_dates
        for label in ('명세월:XX','청구월:','결제월2032-13','결제일2032-13',
                      '청구연월：??','청구월20XX-05','결제월:','결제월2032.1O',
                      '2032년13월 결제월','결제월2032.05.14','2032.05.14 결제월'):
            with self.subTest(label=label):
                r=annual(cutoff=False,labels=[label])
                self.assertTrue(any('명세월 인쇄 근거 상충' in e for e in r['errors']))
                self.assertTrue(all('statement_month' in row['field_issues'] for row in r['rows']))
                apply_blank_adjustment_dates(r)
                self.assertEqual(r['policy_date_rows'],0)
                self.assertTrue(all(x['date'] is None for x in r['rows'][-2:]))
    def test_generic_title_and_low_confidence_unparsed_value_are_not_claims(self):
        for labels in ((),('이용대금명세서',),('명세서',),('청구월',)):
            with self.subTest(labels=labels):
                r=annual(cutoff=False,labels=labels)
                self.assertEqual(r['errors'],[])
                self.assertTrue(all(x['statement_month'] is None for x in r['rows']))
        low=token('명세월:XX',.22,.018,.2);low['score']=.40
        r=sh.parse(ordinary([low],cutoff=False))
        self.assertEqual(r['errors'],PHYSICAL_ONLY)
        # Separately recognized label and value must each meet the confidence
        # floor. A high-confidence empty delimiter alone remains malformed.
        label=token('명세월:',.14,.017,.08);value=token('XX',.21,.017,.03)
        r=sh.parse(ordinary([label,value],cutoff=False))
        self.assertTrue(any('명세월 인쇄 근거 상충' in e for e in r['errors']))
        value['score']=.40
        r=sh.parse(ordinary([label,value],cutoff=False));self.assertEqual(r['errors'],PHYSICAL_ONLY)
    def test_explicit_payment_month_does_not_create_statement_month(self):
        for label in ('결제월2032-06','2032년6월 결제월','납부월2032.06'):
            with self.subTest(label=label):
                r=annual(cutoff=False,labels=[label]);self.assertEqual(r['errors'],[])
                self.assertTrue(all(x['statement_month'] is None and x['printed_statement_month'] is None
                                    and x['payment_month']=='2032-06' for x in r['rows']))
        r=annual(cutoff=False,labels=['결제월2032.06','결제월2032.06']);self.assertEqual(r['errors'],[])
        r=annual(cutoff=False,labels=['결제월2032.06','결제월2032.07']);self.assertTrue(r['errors'])
        for day,ok in (('2032.06.01',True),('2032.07.01',False)):
            r=sh.parse(ordinary(['결제월2032.06',token('결제일'+day,.85,.095,.20)],cutoff=False))
            if ok:self.assertEqual(r['errors'],PHYSICAL_ONLY)
            else:self.assertTrue(any('명세월 인쇄 근거 상충' in e for e in r['errors']))
    def test_legible_month_without_year_is_not_guessed(self):
        r=annual(cutoff=False,labels=['청구월5월','결제월6월'])
        self.assertEqual(r['errors'],[])
        self.assertTrue(all(x['statement_month'] is None and x['printed_statement_month'] is None
                            and x['payment_month'] is None for x in r['rows']))
        for labels in (('명세월5월','청구월6월'),('명세월5월','청구월2032.06'),
                       ('결제월6월','결제월2032.07'),('결제월13월',)):
            with self.subTest(labels=labels):
                r=annual(cutoff=False,labels=labels)
                self.assertTrue(any('명세월 인쇄 근거 상충' in e for e in r['errors']))

    def test_actual_period_conflict_and_monetary_mismatch_still_fail(self):
        r=sh.parse(ordinary(['일시불/할부 2032.03.15~2032.04.14']))
        self.assertTrue(r['errors'])
        d=ordinary(cutoff=False)
        for t in d['pages'][0]['tokens']:
            if t['text']=='305원':t['text']='306원'
        r=sh.parse(d);self.assertTrue(any(not c['ok'] for c in r['checks']))
        self.assertTrue(r['errors'])

if __name__=='__main__':unittest.main(verbosity=2)
