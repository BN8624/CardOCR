"""Synthetic Samsung header-provenance tests; no OCR/PDFium."""
import copy,unittest
from samsung_parser import parse,printed_month_evidence
from samsung_gap import parse_gapped
from test_samsung_parser import demo
def token(text,score=.99,box=None):
    return {'text':text,'score':score,'box':box or [2,2,90,8]}
fields=('statement_month_basis','usage_period_end_month','printed_statement_month','payment_month')
def pg(tokens=()):
    p=demo()['pages'][0]
    p['tokens']=[token(t) if isinstance(t,str) else t for t in tokens]
    return p

class Provenance(unittest.TestCase):
    def test_default_usage_month_no_inference(self):
        r=parse({'pages':[pg()]})
        self.assertFalse(r['errors'])
        for row in r['rows']:
            self.assertEqual(row['statement_month'],'2032-01')
            self.assertEqual(row['statement_month_basis'],'usage_period_end')
            self.assertEqual(row['usage_period_end_month'],'2032-01')
            self.assertIsNone(row['printed_statement_month'])
            self.assertIsNone(row['payment_month'])
    def test_explicit_labels_do_not_replace_scope(self):
        b=parse({'pages':[pg()]})
        r=parse({'pages':[pg(['청구년월:2032년 02월','결제일 2032년 03월 01일'])]})
        self.assertFalse(r['errors']);self.assertEqual(r['checks'],b['checks'])
        for row,original in zip(r['rows'],b['rows']):
            self.assertEqual(row['printed_statement_month'],'2032-02');self.assertEqual(row['payment_month'],'2032-03')
            self.assertEqual({k:v for k,v in row.items() if k not in fields},{k:v for k,v in original.items() if k not in fields})
    def test_partial_unlabelled_and_adjacent_ignored(self):
        r=parse({'pages':[pg(['2032년 02월','청구월','2032-02','결제일 02월 03일','이용일 2032년 01월 02일',
            token('결제일2032-02-03',box=[2,50,90,58])])]})
        for row in r['rows']:
            self.assertIsNone(row['printed_statement_month']);self.assertIsNone(row['payment_month'])
    def test_invalid_low_confidence_and_conflicts(self):
        for labels in (['결제일2032-02-31'],[token('결제일2032-02-01',.4)],
                       ['결제월2032-02','결제일2032-03-01'],
                       ['결제일2032-02-01','결제일2032-02-31']):
            r=parse({'pages':[pg(labels)]});self.assertIsNone(r['rows'][0]['payment_month'])
            self.assertTrue(r['errors'])
        r=parse({'pages':[pg(['청구월2032-02','명세월2032-03'])]})
        self.assertIsNone(r['rows'][0]['printed_statement_month']);self.assertTrue(r['errors'])
    def test_absent_unbound_or_compound_label_is_optional(self):
        baseline=parse({'pages':[pg()]})
        r=parse({'pages':[pg(['청구월','2032-02','결제월','2032-03',
                               '청구월별 이용내역','결제일정','이용일2032-01-02'])]})
        self.assertFalse(r['errors']);self.assertEqual(r['rows'],baseline['rows'])
        self.assertEqual(r['checks'],baseline['checks'])
        self.assertEqual(r['physical_pages'],baseline['physical_pages'])

    def test_malformed_explicit_value_blocks_normal_without_false_money_failure(self):
        baseline=parse({'pages':[pg()]})
        examples=[
            ('printed_statement_month',['청구월2032-13']),
            ('printed_statement_month',['청구월:XX']),
            ('printed_statement_month',['청구월:']),
            ('printed_statement_month',['청구월2032-02','명세월2032-XX']),
            ('printed_statement_month',[token('청구월2032-02',.4)]),
            ('printed_statement_month',['청구월2032-02','명세월2032-03']),
            ('payment_month',['결제일2032-02-31']),
            ('payment_month',['결제일 O2월03일']),
            ('payment_month',['납부월:2032-13']),
            ('payment_month',['결제월2032-02','결제일2032-03-01']),
            ('payment_month',[token('결제월2032-02',.42)]),
        ]
        for field,labels in examples:
            with self.subTest(field=field,labels=labels):
                r=parse({'pages':[pg(labels)]})
                self.assertTrue(r['errors'])
                self.assertEqual(len(r['rows']),4)
                self.assertTrue(all(row[field] is None for row in r['rows']))
                self.assertEqual(r['checks'],baseline['checks'])
                self.assertEqual(r['physical_pages'],baseline['physical_pages'])
                self.assertEqual(r['rows'],baseline['rows'])

    def test_malformed_month_does_not_bypass_other_original_guards(self):
        for bad in ('amount','witness'):
            with self.subTest(bad=bad):
                p=pg(['청구월2032-13'])
                if bad=='amount':p['samsung_grid']['rows'][-1]['principal']['text']='10,001'
                else:p['samsung_grid']['physical_separator_verified']=False
                r=parse({'pages':[p]})
                self.assertTrue(r['errors'])
                self.assertTrue(any('청구연월' in e for e in r['errors']))
                if bad=='amount':self.assertTrue(any(not c['ok'] for c in r['checks']))
                else:self.assertEqual(r['physical_pages'],[])

    def test_same_month_repeated_labels_allowed(self):
        r=parse({'pages':[pg(['청구월2032-02','명세월2032년2월','결제월2032.03','결제일2032.03.01'])]})
        self.assertFalse(r['errors'])
        self.assertEqual((r['rows'][0]['printed_statement_month'],r['rows'][0]['payment_month']),('2032-02','2032-03'))
    def test_gap_isolation_and_ancillary(self):
        front=pg(['삼성카드','할부가격','청구월2032-02','결제일2032-03-01'])
        later=pg(['삼성카드','할부가격','결제일2033-02-01']);later['page']=3
        later['samsung_grid']['meta']['period']['text']='[일시불/할부 이용기간] 2032년 12월 09일-2033년 01월 08일'
        d={'schema':1,'pages':[front,{'page':2,'width':100,'height':150,'tokens':[],'page_error':'empty_ocr'},later]}
        r=parse_gapped(d);self.assertTrue(r['errors']);self.assertEqual(r['covered_pages'],[1,3])
        self.assertEqual(len(r['rows']),8)
        for row in r['rows'][:4]:
            self.assertEqual((row['statement_scope'],row['usage_period_end_month'],row['printed_statement_month'],row['payment_month']),('SAMSUNG:page:1','2032-01','2032-02','2032-03'))
        for row in r['rows'][4:]:
            self.assertEqual((row['statement_scope'],row['usage_period_end_month'],row['printed_statement_month'],row['payment_month']),('SAMSUNG:page:3','2033-01',None,'2033-02'))
        self.assertEqual(r['rows'][1]['linked_source'],'1쪽 표 1행')
        self.assertEqual(r['rows'][5]['linked_source'],'3쪽 표 1행')
        self.assertTrue(all(not c.get('candidate_scope_verified') for c in r['checks']))
    def test_usage_missing_separate_printed_fields(self):
        p=pg(['청구월2032-02','결제일2032-03-01']);p['samsung_grid']['meta']['period']['text']=''
        r=parse({'pages':[p]});self.assertTrue(r['errors'])
        for row in r['rows']:
            self.assertIsNone(row['statement_month']);self.assertIsNone(row['statement_month_basis']);self.assertIsNone(row['usage_period_end_month'])
            self.assertEqual(row['printed_statement_month'],'2032-02')
            self.assertEqual(row['payment_month'],'2032-03')
if __name__=='__main__':unittest.main()
