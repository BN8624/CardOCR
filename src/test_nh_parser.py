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
    @staticmethod
    def coverless():
        d=fixture()
        pg=d['pages'][1];pg['page']=1
        pg['tokens']=[t for t in pg['tokens'] if 'PAGE' not in t['text']]
        return {'schema':1,'pages':[pg]}

    def test_coverless_exact_detail_review_and_auto_route(self):
        from dispatch import identify,parse_document
        d=self.coverless()
        self.assertEqual(identify(d)[0],'NH')
        r=parse_document(d,'auto')
        self.assertEqual(len(r['rows']),2)
        self.assertEqual([v['billed_principal'] for v in r['rows']],[90,-5])
        self.assertEqual([v['fee'] for v in r['rows']],[9,0])
        self.assertEqual([v['statement_month'] for v in r['rows']],[None,None])
        self.assertTrue(r['errors'])
        self.assertEqual(r['physical_required_pages'],[1])
        self.assertFalse(r['physical_pages'])
        self.assertFalse(r['excluded_pages'])
        self.assertTrue(all(v['statement_scope']=='NH:detail:1' for v in r['rows']))

    def test_displaced_detail_and_tall_page(self):
        from dispatch import identify,parse_document
        for shift,padding in ((150,150),(350,350),(500,500),(0,3000)):
            d=self.coverless();p=d['pages'][0];p['height']+=padding
            for t in p['tokens']:
                t['box'][1]+=shift;t['box'][3]+=shift
            self.assertEqual(identify(d)[0],'NH')
            r=parse_document(d,'auto');self.assertEqual([v['billed_principal'] for v in r['rows']],[90,-5]);self.assertTrue(r['errors'])

    def test_displaced_header_rejects_missing_duplicate_earlier_row_and_footer(self):
        from dispatch import identify
        for mode in ('missing','duplicate','earlier','footer','missing_total'):
            d=self.coverless();p=d['pages'][0];p['height']+=500
            for t in p['tokens']:
                t['box'][1]+=500;t['box'][3]+=500
            if mode=='missing':p['tokens'].pop(0)
            elif mode=='duplicate':p['tokens'].append(token('원금',.633,.52))
            elif mode=='earlier':p['tokens'].append(token(123,.65,.3))
            elif mode=='footer':
                # A header at the end cannot claim transactions above it.
                for t in p['tokens'][:6]:t['box'][1]+=500;t['box'][3]+=500
            elif mode=='missing_total':p['tokens']=[t for t in p['tokens'] if t['box'][1]<755]
            self.assertIsNone(identify(d)[0],mode)

    def test_conflicting_period_withholds_only_inferred_year(self):
        from dispatch import parse_document
        for shift in (0,500):
            d=self.coverless();p=d['pages'][0];p['height']+=shift
            for t in p['tokens']:
                t['box'][1]+=shift;t['box'][3]+=shift
            t=copy.deepcopy(p['tokens'][6])
            t['text']=t['text'].replace('2032.03.06','2033.03.06').replace('2032.02.07','2033.02.07')
            p['tokens'].append(t)
            r=parse_document(d,'NH')
            self.assertEqual([x['date'] for x in r['rows']],['2032-02-01',None])
            self.assertEqual(r['rows'][1]['original_date'],'03/03')
            self.assertIn('date',r['rows'][1]['field_issues'])
            self.assertTrue(r['errors'])

    def test_period_label_not_advisory_prose(self):
        from nh_parser import normalize,period_claim_conflict,period_on_page,direct_period_end_month
        for text in ('결제일별 이용기간에 사용하신 내역이라도 청구됩니다.',
                     '이용기간에 사용하신 내역 2032.02.07~2032.03.06 안내',
                     '다음 이용기간은 별도 안내', '일시불/할부 이용기간에 사용하신 내역 안내'):
            pg={'width':1000,'height':1000,'tokens':[token(text,.55,.025)]}
            ts=normalize(pg);self.assertFalse(period_claim_conflict(ts),text)
            self.assertIsNone(period_on_page(ts));self.assertIsNone(direct_period_end_month(ts))
        for text in ('이용기간: 오류','이용기간','이용기간 [일시불/할부] 잘림','일시불/할부 이용기간 잘림',
                     '이용기간 2032.03.06~2032.02.01', '이용기간 2032.02.30~2032.03.06'):
            pg={'width':1000,'height':1000,'tokens':[token(text,.55,.025)]}
            self.assertTrue(period_claim_conflict(normalize(pg)),text)
        d=fixture();pg=d['pages'][1];pg['tokens'].append(token('결제일별 이용기간에 사용하신 내역이라도 청구됩니다.',.55,.09))
        clean=fixture();a=parse(clean);b=parse(d)
        self.assertEqual([r['date'] for r in a['rows']],[r['date'] for r in b['rows']]);self.assertEqual(a['errors'],b['errors'])

    def test_coverless_without_period_keeps_full_date_not_guessed_year(self):
        from dispatch import identify,parse_document
        d=self.coverless()
        d['pages'][0]['tokens']=[t for t in d['pages'][0]['tokens'] if '이용기간' not in t['text']]
        self.assertIsNone(identify(d)[0])
        r=parse_document(d,'NH')
        self.assertEqual(len(r['rows']),2)
        self.assertEqual([v['date'] for v in r['rows']],['2032-02-01',None])
        self.assertEqual([v['statement_month'] for v in r['rows']],[None,None])
        self.assertTrue(r['errors'])

    def test_coverless_tall_title_and_missing_total_fail_closed(self):
        from dispatch import identify,parse_document
        d=self.coverless();d['pages'][0]['height']=2000
        d['pages'][0]['tokens'].append(token('3월 이용대금명세서',.55,.012))
        r=parse_document(d,'NH')
        self.assertEqual(len(r['rows']),2)
        self.assertTrue(r['errors'])
        d['pages'][0]['tokens']=[t for t in d['pages'][0]['tokens'] if t['box'][1]<255]
        r=parse_document(d,'NH')
        self.assertEqual(len(r['rows']),2)
        self.assertTrue(r['errors'])

    def test_coverless_merchant_brand_is_not_issuer_title(self):
        from dispatch import identify,parse_document
        from nh_parser import coverless_merchant_indices
        for brand in ('현대카드','신한카드','삼성카드'):
            with self.subTest(brand=brand):
                d=self.coverless();p=d['pages'][0]
                i=next(i for i,t in enumerate(p['tokens']) if t['box'][1]>110 and
                       185<sum(t['box'][::2])/2<215)
                p['tokens'][i]['text']=brand+'가상점포'
                self.assertIn(i,coverless_merchant_indices(p)[1])
                self.assertEqual(identify(d)[0],'NH')
                r=parse_document(d,'auto')
                self.assertEqual(len(r['rows']),2);self.assertTrue(r['errors'])
                self.assertIn(brand,r['rows'][0]['merchant'])
                p['tokens'].append(token(brand,.12,.01))
                self.assertNotEqual(identify(d)[0],'NH')
                self.assertNotIn(len(p['tokens'])-1,coverless_merchant_indices(p)[1])


    def test_coverless_explicit_other_card_notice_after_total(self):
        from dispatch import identify,parse_document
        from nh_parser import coverless_notice_indices
        for label in ('타 카드사 이용 안내: 신한카드 삼성카드',
                      '타 카드사 이용 안내: 현대카드'):
            d=self.coverless();p=d['pages'][0]
            p['tokens'].append(token(label,.5,.95,.4))
            self.assertEqual(coverless_notice_indices(p),{len(p['tokens'])-1})
            self.assertEqual(identify(d)[0],'NH')
            r=parse_document(d)
            self.assertEqual([v['billed_principal'] for v in r['rows']],[90,-5])
            self.assertTrue(r['errors'])
            self.assertEqual(p['tokens'][-1]['text'],label)

    def test_coverless_notice_not_a_blanket_brand_exception(self):
        from dispatch import identify
        from nh_parser import coverless_notice_indices
        notice='타 카드사 이용 안내: 신한카드 삼성카드'
        for text,y,extra in (
            (notice,.01,None),(notice,.18,None),
            ('현대카드',.95,None),('현대카드 결제 상세내역',.95,None),
            ('타 카드사 이용 안내: 신한카드 결제 상세내역',.95,None),
            (notice,.95,token('결제 상세내역',.25,.98)),
            (notice,.95,token('100',.7,.98)),
            (notice,.95,token('총합계',.13,.98)),
        ):
            d=self.coverless();p=d['pages'][0]
            p['tokens'].append(token(text,.5,y,.4))
            if extra:p['tokens'].append(extra)
            self.assertFalse(coverless_notice_indices(p))
            self.assertNotEqual(identify(d)[0],'NH')
        d=self.coverless();p=d['pages'][0]
        p['tokens'].append(token(notice,.5,.95,.4))
        p['tokens'][-1]['score']=.5
        self.assertFalse(coverless_notice_indices(p))

    def test_coverless_notice_does_not_mask_foreign_document(self):
        from dispatch import identify,parse_document
        from test_hyundai_compact import sample
        d=self.coverless()
        d['pages'][0]['tokens'].append(token('타 카드사 이용 안내: 현대카드',.5,.95,.4))
        p=sample()['pages'][0];p['page']=2;d['pages'].append(p)
        self.assertNotEqual(identify(d)[0],'NH')
        r=parse_document(d,'HYUNDAI')
        self.assertTrue(r['errors'])
        self.assertTrue(any('NH 상세표 구조' in e for e in r['errors']))

    def test_coverless_unproved_merchant_box_is_not_suppressed(self):
        from dispatch import identify
        from nh_parser import coverless_merchant_indices
        for mode in ('overlap','low_conf','duplicate','weak_date','weak_principal'):
            with self.subTest(mode=mode):
                d=self.coverless();p=d['pages'][0]
                i=next(i for i,t in enumerate(p['tokens']) if t['box'][1]>110 and
                       185<sum(t['box'][::2])/2<215)
                t=p['tokens'][i];t['text']='현대카드가상'
                if mode=='overlap':t['box'][0]=90
                elif mode=='low_conf':t['score']=.55
                elif mode=='duplicate':p['tokens'].append(copy.deepcopy(t))
                elif mode=='weak_date':next(q for q in p['tokens'] if q['text']=='2032-02-01')['score']=.55
                elif mode=='weak_principal':next(q for q in p['tokens'] if q['text']=='90')['score']=.55
                self.assertNotIn(i,coverless_merchant_indices(p)[1])
                self.assertNotEqual(identify(d)[0],'NH')

    def test_coverless_mixed_foreign_and_unknown_pages_report_uncertainty(self):
        from dispatch import parse_document
        from test_shinhan_kb import synthetic_sh
        p=self.coverless()
        q=synthetic_sh()['pages'][0];q['page']=2;q['tokens'].append(token('신한카드',.1,.01))
        p['pages'].append(q)
        r=parse_document(p,'auto')
        self.assertTrue(any('NH 상세표' in x for x in r['errors']))
        self.assertTrue(r['errors']);self.assertNotIn(1,r['covered_pages'])
        d=self.coverless();d['pages'].append(dict(page=2,width=1000,height=1600,tokens=[token('UNKNOWN',.2,.1)]))
        r=parse_document(d,'auto')
        self.assertEqual(len(r['rows']),2);self.assertTrue(r['errors'])
        self.assertNotIn(2,r['covered_pages'])

    def test_coverless_mixed_height_continuation(self):
        from dispatch import parse_document
        d=self.coverless();p1=d['pages'][0]
        p2=copy.deepcopy(p1);p2.update(page=2,height=1800)
        p1['tokens']=[t for t in p1['tokens'] if t['box'][1]<145]
        p2['tokens']=[t for t in p2['tokens'] if not 105<t['box'][1]<145]
        d['pages'].append(p2)
        r=parse_document(d,'auto')
        self.assertEqual([v['page'] for v in r['rows']],[1,2])
        self.assertEqual([v['billed_principal'] for v in r['rows']],[90,-5])
        self.assertTrue(r['errors'])
        self.assertEqual(r['physical_required_pages'],[1,2])
    def test_coverless_auto_route_conflicting_period_and_brand(self):
        from dispatch import identify,parse_document
        d=self.coverless()
        d['pages'][0]['tokens'].append(token('이용기간 : [일시불/할부] 2032.03.07 ~ 2032.04.06',.6,.03))
        self.assertIsNone(identify(d)[0])
        r=parse_document(d,'NH')
        self.assertEqual(len(r['rows']),2)
        self.assertTrue(r['errors'])
        self.assertTrue(all('statement_month' in v['field_issues'] for v in r['rows']))
        d=self.coverless()
        d['pages'][0]['tokens'].append(token('삼성카드',.12,.01))
        self.assertNotEqual(identify(d)[0],'NH')
        d=self.coverless()
        d['pages'][0]['tokens']=[t for t in d['pages'][0]['tokens'] if t['box'][1]<255]
        self.assertIsNone(identify(d)[0])
    def test_coverless_incomplete_header_and_missing_transaction(self):
        from dispatch import identify,parse_document
        d=self.coverless()
        d['pages'][0]['tokens']=[t for t in d['pages'][0]['tokens'] if t['text']!='구분']
        self.assertIsNone(identify(d)[0])
        self.assertEqual(parse_document(d,'NH')['rows'],[])
        d=self.coverless()
        d['pages'][0]['tokens']=[t for t in d['pages'][0]['tokens'] if not 145<t['box'][1]<175]
        r=parse_document(d,'NH')
        self.assertEqual(len(r['rows']),1)
        self.assertTrue(r['errors'])
        self.assertTrue(any(c.get('metric')=='billed_principal' and not c['ok'] for c in r['checks']))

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

    def test_optional_fee_candidate_model_failure_propagates(self):
        from unittest.mock import patch
        from pipeline_errors import OCRFatalError
        d=fixture();d['pages'][1]['image_path']='synthetic.png'
        with patch('ocr_worker.make_engine',return_value=object()),patch('nh_refine.measure',side_effect=OCRFatalError('optional candidate failure')):
            with self.assertRaises(OCRFatalError):parse(d)

    def test_review_fee_candidate_never_promotes_value(self):
        from unittest.mock import patch
        d=fixture();d['pages'][1]['image_path']='synthetic.png'
        merchant=[r['merchant'] for r in parse(fixture())['rows']]
        readings=[dict(merchant=(merchant[0],.99),day=('2032-02-01',.99),
                       original=('360',.99),principal=('90',.99),fee=('9',.99)),
                  dict(merchant=(merchant[1],.99),day=('03/03',.99),
                       original=('-5',.99),principal=('-5',.99),fee=('O',.99))]
        extra=dict(printed_rows=2,centers=[.12,.16],readings=readings)
        with patch('ocr_worker.make_engine',return_value=object()),patch('nh_refine.measure',return_value=extra):
            before=parse(d)
            readings[1]['fee_review_candidate']=('0',.99)
            after=parse(d)
        self.assertEqual(before['errors'],after['errors'])
        self.assertEqual(before['checks'],after['checks'])
        self.assertEqual(before['rows'][0],after['rows'][0])
        self.assertEqual(before['rows'][1]['fee'],after['rows'][1]['fee'])
        self.assertIn('fee',after['rows'][1]['field_issues'])
        self.assertTrue(any('0' in x and '미확정' in x for x in after['rows'][1]['field_issues']['fee']))
        # Real Rust review workbook keeps accepted row values and blanks the disputed fee.
        import tempfile
        from pathlib import Path
        from test_audit7_core_entry import CORE,run_core
        from test_audit6_core_entry import cells
        self.assertTrue(CORE.is_file())
        for x in (before,after):
            x.update(schema=1,source_page_count=2,physical_required_pages=[2],
                     physical_pages=[{'page':2,'row_ids':['p2r1','p2r2']}])
            for i,row in enumerate(x['rows'],1):row['physical_row_id']='p2r'+str(i)
        with tempfile.TemporaryDirectory() as td:
            for i,x in enumerate((before,after)):
                rc,info,o=run_core(CORE,x,Path(td),f'review_{i}',review=True)
                self.assertEqual(rc,2);self.assertTrue(info['review_saved'])
                c=cells(Path(info['output']))
                self.assertEqual([c[k][0] for k in ('L2','M2','N2')],['90','9','99'])
                self.assertIsNone(c.get('M3',(None,))[0]);self.assertIsNone(c.get('N3',(None,))[0])
                import zipfile
                with zipfile.ZipFile(info['output']) as z:
                    shared=z.read('xl/sharedStrings.xml').decode('utf8')
                    self.assertEqual('원본 수수료 재판독 참고 후보 0원' in shared,bool(i))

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
