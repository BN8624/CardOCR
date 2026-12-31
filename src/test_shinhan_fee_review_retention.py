"""Synthetic-only regression: retain undated fee candidates for review.
No source statement values or actual document fixtures.
"""
import unittest
from unittest.mock import patch
from test_shinhan_subtotal_faint_fee import fixture,SyntheticRaster,parsed
from test_shinhan_kb import token,row
from test_shinhan_fee import fake_fees
from fee_date_policy import apply_blank_adjustment_dates
from card_table import tight
import shinhan_parser as sh


def fail_subtotal():
    d=fixture();p=d['pages'][0]
    # Grey background in structural blank subtotal lane: token/row label is
    # still clear, but the strict source blank proof must not be loosened.
    p['near_white']=[(.08,.29,225)]
    return d


def fee_rows(r):return [x for x in r['rows'] if x.get('type')=='연회비']


class RetainedFeeReview(unittest.TestCase):
    def test_broken_subtotal_retains_both_rows_but_never_policy_approves(self):
        r=parsed(fail_subtotal());self.assertEqual(len(r['rows']),4)
        fs=fee_rows(r);self.assertEqual(len(fs),2)
        self.assertEqual([(x['original_amount'],x['billed_principal']) for x in fs],[(7700,0),(None,20)])
        self.assertTrue(all('구간 소계 미확증' in x.get('note','') and not x['date_blank_eligible'] and not x['date_blank_verified'] for x in fs))
        apply_blank_adjustment_dates(r);self.assertEqual(r['policy_date_rows'],0)
        self.assertTrue(all(x['date'] is None and 'date' in x['field_issues'] for x in fs))
        self.assertTrue(r['errors'])
    def test_missing_fee_boundary_label_retention_with_current_count_sum(self):
        d=fixture();p=d['pages'][0]
        for t in p['tokens']:
            if t['text']=='연회비합계':t['text']='연회비합계미판독'
        r=parsed(d);fs=fee_rows(r);self.assertEqual(len(fs),2)
        self.assertTrue(any(c['metric']=='rows' and c['ok'] for c in r['checks'] if c.get('metric')))
        self.assertTrue(any(c['metric']=='billed_principal' and c['ok'] for c in r['checks'] if c.get('metric')))
        self.assertTrue(r['errors']);self.assertFalse(any(x['date_blank_verified'] for x in fs))
    def test_new_shifted_layout_explicit_generic_annual_fee_signed_value(self):
        d=fake_fees();p=d['pages'][0]
        for t in p['tokens']:
            yy=(t['box'][1]+t['box'][3])/2000
            if t['text']=='기본연회비':t['text']='카드연회비'
            elif t['text']=='서비스연회비가상':t['text']='서비스연회비(가상신규포맷)'
            elif t['text']=='일시불합계':t['text']='일시불기타소계'
            elif t['text']=='연회비합계':t['text']='연회비소계'
            elif abs(yy-.23)<.002 and t['text']=='10':t['text']='-420'
            elif abs(yy-.26)<.002 and t['text']=='20':t['text']='3277'
            elif abs(yy-.29)<.002 and t['text']=='30':t['text']='2857'
            elif abs(yy-.36)<.002 and t['text']=='330':t['text']='3157'
            elif t['text']=='335원':t['text']='3162원'
            if yy>=.078:t['box'][1]+=40;t['box'][3]+=40
        p['tokens']+=row([(.38,'-420')],.27)
        r=parsed(d);fs=fee_rows(r);self.assertEqual(len(fs),2)
        self.assertEqual([(x['original_amount'],x['billed_principal']) for x in fs],[(-420,-420),(None,3277)])
        self.assertTrue(fs[0]['cancel']);self.assertNotIn('original_amount',fs[0]['field_issues']);self.assertNotIn('billed_principal',fs[0]['field_issues'])
        self.assertTrue(all(not x['date_blank_eligible'] and not x['date_blank_verified'] for x in fs));self.assertTrue(r['errors'])
    def test_original_or_principal_sign_disagreement_remains_unconfirmed(self):
        for field,bad,key in (('orig','7700','original_amount'),('principal','10','billed_principal')):
            with self.subTest(money=field):
                d=fail_subtotal();p=d['pages'][0]
                for t in p['tokens']:
                    if t['text']=='7700':t['text']='-7700'
                p['bad_read']=(.23,field,bad)
                r=parsed(d);fs=fee_rows(r);self.assertEqual(len(fs),2)
                self.assertIn(key,fs[0]['field_issues']);self.assertIn('cancel',fs[0]['field_issues'])
                self.assertFalse(fs[0]['date_blank_verified']);self.assertTrue(r['errors'])
    def test_ambiguous_or_unrelated_nondated_not_created_as_fee(self):
        for bad in ('서비스연회비합계','가상정기결제'):
            with self.subTest(label=bad):
                d=fail_subtotal();p=d['pages'][0]
                for t in p['tokens']:
                    if t['text']=='기본연회비':t['text']=bad
                r=parsed(d);self.assertEqual(len(fee_rows(r)),1);self.assertTrue(r['errors'])
        d=fail_subtotal()
        for t in d['pages'][0]['tokens']:
            if t['text']=='기본연회비':t['score']=.49
        r=parsed(d);self.assertEqual(len(fee_rows(r)),1);self.assertTrue(r['errors'])
    def test_token_only_document_cannot_create_review_fee_without_raster(self):
        d=fixture()
        for t in d['pages'][0]['tokens']:
            if t['text']=='연회비합계':t['text']='연회비소계'
        r=sh.parse(d);self.assertEqual(len(r['rows']),2);self.assertTrue(r['errors'])
    def test_crop_label_conflict_retained_but_name_and_type_unconfirmed(self):
        d=fail_subtotal();d['pages'][0]['bad_read']=(.23,'merchant','가상일반상점')
        r=parsed(d);fs=fee_rows(r);self.assertEqual(len(fs),2)
        self.assertIn('merchant',fs[0]['field_issues']);self.assertIn('type',fs[0]['field_issues'])
        self.assertEqual(fs[0]['billed_principal'],0);self.assertNotIn('billed_principal',fs[0]['field_issues'])
        self.assertFalse(fs[0]['date_blank_verified'])
    def test_original_valid_subtotals_preserve_existing_normal_policy(self):
        r=parsed(fixture());self.assertEqual(r['errors'],[])
        self.assertTrue(all(x['date_blank_verified'] for x in fee_rows(r)))
        self.assertFalse(any('구간 소계 미확증' in x.get('note','') for x in fee_rows(r)))
        apply_blank_adjustment_dates(r);self.assertEqual(r['policy_date_rows'],2)

if __name__=='__main__':unittest.main()
