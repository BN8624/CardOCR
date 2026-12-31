import copy,unittest
from nh_parser import parse, amount, iso_date


def token(text,x,y,width=.036):
    return {'text':str(text),'score':.99,'box':[1000*(x-width/2),1000*(y-.004),1000*(x+width/2),1000*(y+.004)]}

def fixture(mo=3):
    month=f'{mo:02}';prev=f'{mo-1:02}'
    cover=[token('NH농협카드',.12,.03),token(f'{mo}월 이용대금명세서',.65,.03),token(f'결제일 2032년 {mo}월 19일',.2,.23),
           token('이번 달 입금하실 금액',.2,.35),token('94원',.2,.38),token('다음페이지에 이어집니다.[1/2]PAGE',.8,.97)]
    table=[token(k,x,.05) for k,x in [('가맹점명',.235),('이용금액',.415),('원금',.633),('수수료',.716),('구분',.772),('결제후잔액',.896)]]
    table += [token(f'이용기간 : [일시불/할부] 2032.{prev}.07 ~ 2032.{month}.06',.6,.025)]
    table += [token('2032-02-01',.08,.12),token('예시상회',.20,.12),token(360,.43,.12),token('4/2',.565,.12),token(90,.65,.12),token(9,.72,.12),
              token(f'{month}/03',.08,.16),token('가상점포',.21,.16),token(-5,.43,.16),token(-5,.65,.16),token(0,.72,.16)]
    for lab,y in [('소계',.22),('합계',.26)]:table += [token(lab,.13,y),token(85,.65,y),token(9,.72,y)]
    table += [token('마지막페이지입니다.[2/2]PAGE',.82,.97)]
    return {'schema':1,'pages':[{'page':j,'width':1000,'height':1000,'tokens':t} for j,t in [(1,cover),(2,table)]]}

class NHTest(unittest.TestCase):
    def test_normal_and_cancel(self):
        r=parse(fixture()); self.assertEqual(r['errors'],[]);self.assertEqual(len(r['rows']),2);self.assertEqual(r['rows'][0]['original_amount'],360)
        self.assertEqual(r['rows'][0]['billed_amount'],99);self.assertEqual(r['rows'][1]['cancel'],'취소');self.assertIsNone(r['rows'][1]['card'])
    def test_two_months_keep_repeated_original(self):
        d=fixture(); nextm=fixture(4)['pages'];nextm[0]['page']=3;nextm[1]['page']=4
        d['pages']+=nextm;r=parse(d);self.assertEqual(r['errors'],[]);self.assertEqual(len(r['rows']),4)
        self.assertEqual(r['rows'][0]['date'], r['rows'][2]['date']);self.assertNotEqual(r['rows'][0]['statement_month'],r['rows'][2]['statement_month'])
    def test_repeated_cover_month_stops(self):
        d=fixture();more=fixture()['pages'];more[0]['page']=3;more[1]['page']=4
        d['pages']+=more;self.assertTrue(parse(d)['errors'])
    def test_unreadable_zero_is_never_invented(self):
        d=fixture()
        for t in d['pages'][1]['tokens']:
            if t['text']=='0':t['text']='O'
        r=parse(d);self.assertIsNone(r['rows'][1]['fee']);self.assertTrue(r['errors'])
    def test_unknown_fee_keeps_printed_total_for_review(self):
        d=fixture()
        for t in d['pages'][1]['tokens']:
            if t['text']=='0':t['text']='O'
        r=parse(d); fee=[c for c in r['checks'] if c.get('metric')=='fee']
        self.assertEqual(len(fee),1);self.assertEqual(fee[0]['expected'],9);self.assertIsNone(fee[0]['actual']);self.assertFalse(fee[0]['ok'])
    def test_zero_fee_residual_does_not_prove_two_unreadable_rows(self):
        d=fixture()
        # A charge and its reversal could have net fee 0 (+9 and -9).
        # Cover, subtotal and total all reconcile at 85, but the two
        # unreadable fee fields must not be assigned zero.
        for t in d['pages'][0]['tokens']:
            if t['text']=='94원':t['text']='85원'
        for t in d['pages'][1]['tokens']:
            if t['text'] in ('9','0'):
                t['text']='?' if t['box'][1]<200 else '0'
        r=parse(d)
        self.assertEqual(len(r['rows']),2)
        self.assertTrue(r['errors'])
        self.assertEqual([x['fee'] for x in r['rows']],[None,None])
        self.assertEqual([x['billed_amount'] for x in r['rows']],[None,None])
        for row in r['rows']:
            self.assertIn('fee',row['field_issues'])
            self.assertIn('billed_amount',row['field_issues'])
        fee=[c for c in r['checks'] if c.get('metric')=='fee']
        self.assertEqual(len(fee),1)
        self.assertEqual(fee[0]['expected'],0)
        self.assertIsNone(fee[0]['actual'])
        self.assertFalse(fee[0]['ok'])

    def test_matching_subtotal_cannot_clear_offsetting_fee_reread_issues(self):
        from unittest.mock import patch
        d=fixture()
        d['pages'][1]['image_path']='synthetic.png'
        # The primary candidates 9 and 0 agree with the printed sum 9;
        # the same sum also allows the reread candidates 10 and -1.
        merchant=[r['merchant'] for r in parse(fixture())['rows']]
        readings=[
            dict(merchant=(merchant[0],.99),day=('2032-02-01',.99),
                 original=('360',.99),principal=('90',.99),fee=('10',.99)),
            dict(merchant=(merchant[1],.99),day=('03/03',.99),
                 original=('-5',.99),principal=('-5',.99),fee=('-1',.99))]
        extra=dict(printed_rows=2,centers=[.12,.16],readings=readings)
        with patch('ocr_worker.make_engine',return_value=object()),patch('nh_refine.measure',return_value=extra):
            r=parse(d)
        self.assertEqual(len(r['rows']),2)
        self.assertTrue(r['errors'])
        for row in r['rows']:
            self.assertIn('fee',row['field_issues'])
            self.assertIn('billed_amount',row['field_issues'])
        # Candidate totals can agree without validating either row.
        self.assertEqual(sum(x['fee'] for x in r['rows']),9)
        for row in r['rows']:
            self.assertEqual(set(row['field_issues']),{'fee','billed_amount'})

    def test_changed_masked_account_stops(self):
        d=fixture();more=fixture(4)['pages'];more[0]['page']=3;more[1]['page']=4
        d['pages'][0]['tokens'].append(token('결제계좌 00*****31',.2,.27))
        more[0]['tokens'].append(token('결제계좌 00*****97',.2,.27));d['pages']+=more
        self.assertTrue(parse(d)['errors'])
    def test_missing_page(self):
        d=fixture();d['pages'][1]['tokens'][-1]['text']='[3/3]PAGE';self.assertTrue(parse(d)['errors'])
    def test_missing_detail(self):
        d=fixture();d['pages'][1]['tokens']=[t for t in d['pages'][1]['tokens'] if not (147 < t['box'][3]<175)];self.assertTrue(parse(d)['errors'])
    def test_changed_fee(self):
        d=fixture()
        for t in d['pages'][1]['tokens']:
            if t['text']=='9' and t['box'][1]<.2*1000:t['text']='7'
        self.assertTrue(parse(d)['errors'])
    def test_unparseable_fields(self):
        d=fixture()
        for t in d['pages'][1]['tokens']:
            if t['text']=='360':t['text']='36O'
        self.assertTrue(parse(d)['errors']);self.assertEqual(len(parse(d)['rows']),2)
    def test_uncertain_year(self):
        d=fixture()
        for t in d['pages'][1]['tokens']:
            if t['text']=='4/2':t['text']='28/21'
            elif t['text']=='2032-02-01':t['text']='02/01'
        self.assertTrue(parse(d)['errors'])
    def test_wrong_merchant_label_not_total(self):
        d=fixture()
        for t in d['pages'][1]['tokens']:
            if t['text']=='예시상회':t['text']='정합계상회'
        self.assertFalse(parse(d)['errors'])
    def test_invalid_money(self):
        for v in ['1.2','1 2,3','12,345,67','12 0','O','3O','']:self.assertIsNone(amount(v))
        self.assertEqual(amount('(7,120)'),-7120)
    def test_date_outside_window_not_shifted(self):
        from nh_parser import date_in_statement
        period=['2032-02-07','2032-03-06']
        self.assertIsNone(date_in_statement('02/01','2032-03',period,None))
        self.assertEqual(date_in_statement('02/10','2032-03',period,None),'2032-02-10')
        self.assertIsNone(date_in_statement('2032-03-07','2032-03',period,(4,2)))
        self.assertIsNone(date_in_statement('02/01','2032-03',period,(4,2)))
        self.assertEqual(date_in_statement('2032-02-01','2032-03',period,(4,2)),'2032-02-01')
        self.assertIsNone(date_in_statement('02/01','2032-03',period,(24,2)))
    def test_field_issues_localize_invalid_fee(self):
        d=fixture()
        for t in d['pages'][1]['tokens']:
            if t['text']=='0':t['text']='O'
        r=parse(d)
        self.assertEqual(r['rows'][0]['field_issues'],{})
        self.assertIn('fee',r['rows'][1]['field_issues'])
        self.assertIn('billed_amount',r['rows'][1]['field_issues'])
        self.assertNotIn('merchant',r['rows'][1]['field_issues'])
        self.assertEqual(r['rows'][1]['confirmed_blank_fields'],[])
    def test_invalid_date(self):
        self.assertIsNone(iso_date('2031-02-29'));self.assertEqual(iso_date('2032-02-29'),'2032-02-29')

if __name__=='__main__':unittest.main()
