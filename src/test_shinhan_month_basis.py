"""Synthetic-only Shinhan month role evidence. No raster/PDF imports."""
import unittest
from copy import deepcopy
import shinhan_parser as sh
from test_shinhan_kb import synthetic_sh,token
def one(d):
    return sh.parse(d)['rows'][0]
class MonthRoles(unittest.TestCase):
    def test_usage_footer_is_not_payment(self):
        r=one(synthetic_sh())
        self.assertEqual(r['statement_month'],'2032-05')
        self.assertEqual(r['statement_month_basis'],'usage_period_end')
        self.assertEqual(r['usage_period_end_month'],'2032-05')
        self.assertIsNone(r['payment_month'])
        self.assertIsNone(r['printed_statement_month'])
    def test_explicit_statement_label(self):
        d=synthetic_sh();d['pages'][0]['tokens'].append(token('2032년5월 이용대금명세서',.22,.018,.25))
        r=one(d)
        self.assertEqual(r['printed_statement_month'],'2032-05')
        self.assertEqual(r['statement_month_basis'],'printed_statement')
        self.assertIsNone(r['payment_month'])
    def test_actual_printed_payment_different_month(self):
        d=synthetic_sh();d['pages'][0]['tokens'].append(token('결제일 2032.06.01',.85,.095,.20))
        r=one(d)
        self.assertEqual(r['payment_month'],'2032-06')
        self.assertEqual(r['statement_month'],'2032-05')
        self.assertEqual(r['statement_month_basis'],'usage_period_end')
    def test_partial_payment_date_never_guessed(self):
        d=synthetic_sh();d['pages'][0]['tokens'].append(token('결제일 6월1일',.85,.095,.20))
        self.assertIsNone(one(d)['payment_month'])
    def test_distinct_printed_month_and_usage_scope(self):
        d=synthetic_sh();d['pages'][0]['tokens'].append(token('2032년6월 이용대금명세서',.22,.018,.25))
        res=sh.parse(d);r=res['rows'][0]
        self.assertEqual(r['statement_month'],'2032-05')
        self.assertEqual(r['printed_statement_month'],'2032-06')
        self.assertEqual(r['statement_month_basis'],'usage_period_end')
        self.assertNotIn('statement_month',r['field_issues'])
    def test_payment_conflict(self):
        d=synthetic_sh();d['pages'][0]['tokens'] += [token('결제일 2032.06.01',.80,.095,.15),token('결제예정일 2032.06.02',.80,.108,.15)]
        res=sh.parse(d);r=res['rows'][0]
        self.assertIsNone(r['payment_month']);self.assertIsNone(r['statement_month_basis'])
        self.assertIn('statement_month',r['field_issues'])
    def test_low_confidence_label(self):
        d=synthetic_sh();v=token('2032년5월 이용대금명세서',.22,.018,.25);v['score']=.45;d['pages'][0]['tokens'].append(v)
        r=one(d)
        self.assertIsNone(r['printed_statement_month']);self.assertEqual(r['statement_month_basis'],'usage_period_end')
    def test_independent_scope_no_payment_inheritance(self):
        d=synthetic_sh();d['pages'][0]['tokens'].append(token('결제일 2032.06.01',.85,.095,.20))
        p=deepcopy(synthetic_sh()['pages'][0]);p['page']=3
        for t in p['tokens']:
            t['text']=t['text'].replace('04. 15','05. 15').replace('05. 14','06. 14').replace('5월 15일','6월 15일').replace('32.05.','32.06.')
        d['pages'].append(p)
        res=sh.parse(d);rows=res['rows']
        second=[r for r in rows if r['page']==3]
        self.assertTrue(second);self.assertTrue(all(r['statement_scope']=='p3' and r['statement_month']=='2032-06' and r['payment_month'] is None for r in second))
    def test_explicit_without_receipt_cutoff(self):
        d=synthetic_sh()
        d['pages'][0]['tokens']=[x for x in d['pages'][0]['tokens'] if '접수' not in x['text']]
        d['pages'][0]['tokens'].append(token('2032년5월 명세서',.22,.018,.25))
        r=one(d);self.assertEqual(r['statement_month_basis'],'printed_statement')
    def test_new_explicit_label_can_resolve_legacy_none(self):
        d=synthetic_sh()
        d['pages'][0]['tokens']=[x for x in d['pages'][0]['tokens'] if '접수' not in x['text']]
        d['pages'][0]['tokens'].append(token('2032년5월 이용대금명세서',.22,.018,.25))
        r=one(d);self.assertEqual(r['statement_month'],'2032-05');self.assertEqual(r['statement_month_basis'],'printed_statement')
    def test_new_explicit_label_conflicting_period_blocks(self):
        d=synthetic_sh()
        d['pages'][0]['tokens']=[x for x in d['pages'][0]['tokens'] if '접수' not in x['text']]
        d['pages'][0]['tokens'].append(token('2032년6월 이용대금명세서',.22,.018,.25))
        r=one(d);self.assertIsNone(r['statement_month']);self.assertIsNone(r['statement_month_basis'])
        self.assertEqual(r['printed_statement_month'],'2032-06')
        self.assertIn('statement_month',r['field_issues'])
    def test_payment_only_no_scope_creation(self):
        d=synthetic_sh()
        d['pages'][0]['tokens']=[x for x in d['pages'][0]['tokens'] if '접수' not in x['text']]
        d['pages'][0]['tokens'].append(token('결제일 2032.06.01',.85,.095,.20))
        r=one(d)
        self.assertIsNone(r['statement_month']);self.assertIsNone(r['statement_month_basis']);self.assertEqual(r['payment_month'],'2032-06')
    def test_fee_token_only_policy_scope_preserved_not_certified(self):
        from test_shinhan_fee import fake_fees
        r=sh.parse(fake_fees())
        fees=[x for x in r['rows'] if x['type']=='연회비']
        self.assertEqual(len(fees),2)
        self.assertTrue(all(x['statement_month_basis']=='usage_period_end' and x['period_end']=='2032-05-14' for x in fees))
        self.assertTrue(all(x['date_blank_eligible'] and not x['date_blank_verified'] and x['date'] is None for x in fees))
    def test_statement_full_date_not_month_dotted(self):
        d=synthetic_sh();d['pages'][0]['tokens'].append(token('명세서2032.05.14',.22,.018,.25))
        r=one(d);self.assertIsNone(r['printed_statement_month']);self.assertIsNone(r['statement_month_basis']);self.assertIn('statement_month',r['field_issues'])
    def test_statement_full_date_not_month_korean(self):
        d=synthetic_sh();d['pages'][0]['tokens'].append(token('명세월2032년5월14일',.22,.018,.25))
        r=one(d);self.assertIsNone(r['printed_statement_month']);self.assertIsNone(r['statement_month_basis']);self.assertIn('statement_month',r['field_issues'])
    def test_explicit_month_boundary_positive(self):
        for label in ('명세월2032.05','2032년5월 이용대금명세서'):
            d=synthetic_sh();d['pages'][0]['tokens'].append(token(label,.22,.018,.25))
            r=one(d);self.assertEqual(r['printed_statement_month'],'2032-05');self.assertEqual(r['statement_month_basis'],'printed_statement')
    def test_usage_unlabelled_not_certified(self):
        d=synthetic_sh()
        d['pages'][0]['tokens'][0]['text']='이용기간 2032.04.15~2032.05.14'
        r=one(d)
        self.assertEqual(r['statement_month'],'2032-05')
        self.assertIsNone(r['usage_period_end_month']);self.assertIsNone(r['statement_month_basis'])
        self.assertIn('statement_month',r['field_issues'])
if __name__=='__main__':unittest.main()
