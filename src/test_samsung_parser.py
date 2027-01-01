"""Synthetic amounts/dates/text only. No data from customer files or OCR caches."""
import copy,unittest
from samsung_parser import parse,cash,period_of,as_date
from datetime import date

def cells(**kw):return {k:{'text':str(v),'score':.99} for k,v in kw.items()}
def demo():
    body=[dict(group='normal',**cells(date='12-25',card='본인001',merchant='시험 가게',original='8,000',principal='7,000',benefit='청구할인',benefit_amount='-300')),
          dict(group='normal',date={'text':'','blank_verified':True,'ink':False,'blank_evidence':'explicit_ancillary_section_visible_blank'},**cells(benefit='청구할인',benefit_amount='-700')),
          dict(group='normal',**cells(date='01-02',card='본인001',merchant='가상 문구',original='2,000',benefit='포인트사용',benefit_amount='-2,000')),
          dict(group='normal_total',**cells(merchant='일시불합계',principal='7,000')),
          dict(group='inst',**cells(date='2031-12-01',card='본인001',merchant='연습 서점',original='9,000',sale='9,000',installment='3/2',principal='3,000',fee='17',balance='3,000')),
          dict(group='inst_total',**cells(merchant='할부합계',principal='3,000',fee='17',balance='3,000')),
          dict(group='total',**cells(merchant='이용금액합계',principal='10,000',fee='17',balance='3,000'))]
    # Synthetic blank cells have a separately supplied optical proof.
    for row in body:
        if row['group'] in ('normal','inst'):
            for k in ('principal','fee','balance','benefit_amount','benefit','points','installment','sale'):
                row.setdefault(k,{'text':'','ink':False,'optical_blank_verified':True})
    witness=[]
    for ix,row in enumerate(body):
        if row['group'] in ('normal','inst'):
            row['physical_row_id']=f'synthetic-row{ix}'
            witness.append({'physical_row_id':row['physical_row_id'],'group':row['group']})
        else:
            for k in ('fee','balance','points'):
                row.setdefault(k,{'text':'','ink':False,'optical_blank_verified':True})
    return {'pages':[{'page':1,'width':100,'height':150,'tokens':[],'samsung_grid':{'meta':cells(period='[일시불/할부 이용기간] 2031년 12월 09일-2032년 01월 08일'),'rows':body,'physical_row_witness':witness,'physical_separator_verified':True}}]}
class Tests(unittest.TestCase):
    def test_control(self):
        r=parse(demo());self.assertFalse(r['errors'],r['errors']);self.assertTrue(all(c['ok'] for c in r['checks']))
        self.assertEqual([x['type'] for x in r['rows']],['일시불','혜택차감','일시불','할부'])
        self.assertEqual(r['rows'][0]['date'],'2031-12-25');self.assertEqual(r['rows'][1]['billed_amount'],None)
        self.assertIsNone(r['rows'][1]['date']);self.assertTrue(r['rows'][1]['date_blank_verified']);self.assertEqual(r['rows'][1]['date_blank_evidence'],'explicit_ancillary_section_visible_blank');self.assertEqual(r['rows'][1]['period_end'],'2032-01-08')
        self.assertEqual(r['rows'][0]['date_source'],'printed');self.assertEqual(r['rows'][0]['date_role'],'usage')
        self.assertEqual(r['rows'][2]['billed_principal'],0);self.assertEqual(r['rows'][3]['billed_amount'],3017)
        self.assertTrue(any(x.get('metric')=='billed_principal' and x['page']==1 for x in r['checks']))
    def test_yearless_date_needs_complete_actual_scope(self):
        window=(date(2031,12,14),date(2032,1,13))
        self.assertEqual(as_date('12-31',window,None,None,False),'2031-12-31')
        self.assertEqual(as_date('01-01',window,None,None,False),'2032-01-01')
        self.assertIsNone(as_date('12-01',window,None,None,False))
        for period in (None,(None,window[1]),(window[0],None),(window[1],window[0])):
            self.assertIsNone(as_date('12-31',period,None,None,False))
        self.assertIsNone(as_date('12-01',(None,window[1]),None,None,False))

    def test_installment_year_requires_current_first_round_scope_or_printed_year(self):
        window=(date(2031,12,14),date(2032,1,13))
        self.assertEqual(as_date('12-31',window,1,3,True),'2031-12-31')
        for step,term in ((None,None),(0,3),(2,3),(24,24),(1,None)):
            self.assertIsNone(as_date('12-31',window,step,term,True))
        self.assertIsNone(as_date('11-01',window,1,3,True))
        self.assertEqual(as_date('2031-11-01',window,2,3,True),'2031-11-01')
        self.assertEqual(as_date('2031-11-01',None,2,3,True),'2031-11-01')
        self.assertIsNone(as_date('2032-02-01',window,2,3,True))
        self.assertIsNone(as_date('2031-11-01',window,None,None,False))
        self.assertIsNone(as_date('2031-02-29',None,None,None,False))

    def test_missing_period_start_withholds_date_in_parser(self):
        d=demo()
        d['pages'][0]['samsung_grid']['meta']['period']['text']='[일시불/할부 이용기간] ?-2032년 01월 08일'
        r=parse(d)
        self.assertIsNone(r['rows'][0]['date'])
        self.assertIn('date',r['rows'][0]['field_issues'])
        self.assertEqual(r['rows'][3]['date'],'2031-12-01')
        self.assertEqual(r['rows'][3]['billed_principal'],3000)

    def test_unlabeled_or_conflicting_period_never_supplies_year(self):
        d=demo();pg=d['pages'][0]
        pg['samsung_grid']['meta']['period']['text']='2031년 12월 09일-2032년 01월 08일'
        r=parse(d);self.assertIsNone(r['rows'][0]['date'])
        self.assertEqual(r['rows'][3]['date'],'2031-12-01')
        for bad in ('2031년 11월 09일-2032년 01월 08일',
                    '2032년 02월 01일-2032년 01월 08일',
                    '2031년 12월 32일-2032년 01월 08일',
                    '2031년 12월 09일-2032년 01월 32일',
                    '2031년 12월 10일-2032년 01월 08일'):
            d=demo();pg=d['pages'][0]
            pg['tokens']=[{'text':'[일시불/할부 이용기간] '+bad,'box':[0,0,100,10]}]
            self.assertIsNone(period_of(pg,pg['samsung_grid']),bad)
            r=parse(d);self.assertIsNone(r['rows'][0]['date'],bad)
            self.assertIn('date',r['rows'][0]['field_issues'])

    def check(self,mut):
        d=demo();mut(d['pages'][0]['samsung_grid']['rows']);self.assertTrue(parse(d)['errors'])
    def test_discount_unverified_blank(self):
        d=demo();d['pages'][0]['samsung_grid']['rows'][1].pop('date')
        r=parse(d);self.assertTrue(r['errors']);self.assertIsNone(r['rows'][1]['date'])
        self.assertTrue(r['rows'][1]['date_blank_eligible']);self.assertFalse(r['rows'][1]['date_blank_verified'])
    def test_missing_normal_date_not_eligible(self):
        d=demo();d['pages'][0]['samsung_grid']['rows'][0].pop('date')
        r=parse(d);self.assertTrue(r['errors']);self.assertFalse(r['rows'][0]['date_blank_eligible'])
        self.assertIsNone(r['rows'][0]['date'])
    def test_unlabeled_period_not_defaultable(self):
        d=demo();d['pages'][0]['samsung_grid']['meta']=cells(period='2031년 12월 09일-2032년 01월 08일')
        r=parse(d);self.assertIsNone(r['rows'][1]['period_end']);self.assertIsNone(r['rows'][1]['date'])
    def test_page_scopes_isolated(self):
        d=demo();other=copy.deepcopy(d['pages'][0]);other['page']=2
        d['pages'].append(other);r=parse(d)
        self.assertNotEqual(r['rows'][0]['statement_scope'],r['rows'][4]['statement_scope'])
    def test_ink_not_blank_even_if_flag(self):
        d=demo();d['pages'][0]['samsung_grid']['rows'][1]['date']['ink']=True
        r=parse(d);self.assertFalse(r['rows'][1]['date_blank_verified']);self.assertTrue(r['errors'])
    def test_optical_blank_without_independent_evidence(self):
        d=demo();d['pages'][0]['samsung_grid']['rows'][1]['date'].pop('blank_evidence')
        r=parse(d);self.assertFalse(r['rows'][1]['date_blank_verified']);self.assertIsNone(r['rows'][1]['date_blank_evidence'])
    def test_optical_blank_failed_page_controls(self):
        d=demo();d['pages'][0]['samsung_grid']['rows'][-1].update(cells(principal=10001))
        r=parse(d);self.assertFalse(r['rows'][1]['date_blank_verified']);self.assertIsNone(r['rows'][1]['date'])
    def test_printed_ancillary_date_never_overwritten(self):
        d=demo();d['pages'][0]['samsung_grid']['rows'][1]['date']={'text':'01-03','score':.99}
        r=parse(d);self.assertEqual(r['rows'][1]['date'],'2032-01-03')
        self.assertEqual(r['rows'][1]['date_source'],'printed');self.assertFalse(r['rows'][1]['date_blank_eligible'])
    def test_review_fields_conflict_and_dependency(self):
        d=demo();r=d['pages'][0]['samsung_grid']['rows'][0]
        r['fee']={'text':'1O','score':.99}
        r['principal']['alt']={'text':'7001','score':.99}
        out=parse(d)['rows'][0]
        self.assertIn('fee',out['field_issues']);self.assertIn('billed_principal',out['field_issues'])
        self.assertIn('billed_amount',out['field_issues']);self.assertNotIn('fee',out['confirmed_blank_fields'])
    def test_confirmed_optional_and_not_implicit_zero(self):
        d=demo();r=parse(d)['rows'][0]
        self.assertIn('fee',r['confirmed_blank_fields']);self.assertIsNone(r['fee'])
        d['pages'][0]['samsung_grid']['rows'][0].pop('fee')
        v=parse(d)['rows'][0]
        self.assertIn('fee',v['field_issues']);self.assertIn('billed_amount',v['field_issues'])
    def test_merchant_candidate_not_confirmed(self):
        d=demo();d['pages'][0]['samsung_grid']['rows'][0]['merchant']['score']=.5
        r=parse(d)['rows'][0]
        self.assertIn('merchant',r['field_issues']);self.assertEqual(r['merchant'],'시험 가게')
    def test_bad_installment_fields(self):
        d=demo();d['pages'][0]['samsung_grid']['rows'][4]['installment']['text']='3/?'
        r=parse(d)['rows'][3]
        self.assertIn('installment_months',r['field_issues']);self.assertIn('installment_round',r['field_issues'])
    def test_ancillary_proof_no_charge(self):
        r=parse(demo())['rows'][1]
        self.assertTrue(r['ancillary_nonbilling_verified']);self.assertEqual(r['linked_source'],'1쪽 표 1행')
        self.assertEqual(r['field_issues'],{});self.assertIsNone(r['billed_amount'])
    def test_bad_total_global_not_all_fields(self):
        d=demo();d['pages'][0]['samsung_grid']['rows'][-1].update(cells(principal=10001))
        r=parse(d);self.assertTrue(r['errors']);self.assertEqual(r['rows'][2]['field_issues'],{})
    def test_card_ocr_edge_rule_not_identity_conflict(self):
        d=demo();c=d['pages'][0]['samsung_grid']['rows'][0]['card']
        c['alt']={'text':'_본인001','score':.95}
        self.assertNotIn('card',parse(d)['rows'][0]['field_issues'])
        c['alt']['text']='_본인002'
        self.assertIn('card',parse(d)['rows'][0]['field_issues'])
        c['alt']['text']='_가족001'
        self.assertIn('card',parse(d)['rows'][0]['field_issues'])
    def test_changed_total(self): self.check(lambda x:x[-1].update(cells(principal=10001)))
    def test_omitted_detail(self):self.check(lambda x:x.pop(0))
    def test_benefit_orphan(self):self.check(lambda x:x.insert(0,x.pop(1)))
    def test_non_point_blank_is_not_zero(self):self.check(lambda x:x[2].update(cells(benefit='현금리워드')))
    def test_alt_conflict(self):self.check(lambda x:x[0]['original'].update(alt={'text':'8,100','score':1.0}))
    def test_missing_digits(self):self.check(lambda x:x[0].update(cells(principal='7,0?0')))
    def test_account_card_missing(self):self.check(lambda x:x[0].pop('card'))
    def test_merchant_conflict(self):self.check(lambda x:x[0]['merchant'].update(alt={'text':'연습 책방','score':1.0}))
    def test_duplicate_pages(self):
        d=demo();t=copy.deepcopy(d['pages'][0]);t['page']=2;d['pages'].append(t);self.assertTrue(parse(d)['errors'])
    def test_invalid_date(self):self.check(lambda x:x[0].update(cells(date='02-30')))
    def test_unknown_scope(self):self.check(lambda x:x.pop(-2))
    def test_principal_not_inferred_from_total(self):self.check(lambda x:x[0].pop('principal'))
    def test_long_installment_year_ambiguous(self):self.check(lambda x:x[4].update(cells(date='12-01',installment='36/25')))
    def test_no_cash_range_as_billing_month(self):
        d=demo();p=d['pages'][0];p['samsung_grid']['meta']=cells(period='[일시불/할부 이용기간] 훼손-[단기카드대출 이용기간] 2031년 11월 22일-2031년 12월 21일')
        self.assertTrue(parse(d)['errors'])
    def test_decimal_and_noise_block(self):
        for x in ['12,34','1.02','2O0','1,000-', '--1'] :self.assertIsNone(cash(x))
if __name__=='__main__':unittest.main()
