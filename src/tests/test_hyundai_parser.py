"""Synthetic only. No real statement identifiers, merchants or transaction data."""
from copy import deepcopy
import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from hyundai_parser import parse,number,_v,_date

def cell(s):
    v=[] if s=='' else [str(s)];return {'primary':v,'secondary':[(t,1.0) for t in v]}
def row(i,md,merch,orig,benefit,bill,fee=0):
    return {'y':i*25,'cells':[cell(x) for x in [md,'실험카드상품',merch,orig,0,0,'',benefit,bill,0,fee]]}
def summary(i,caption,ct,bill,fee):
    r=row(i,'',f'{caption} {ct} 건',0,0,bill,fee);r['cells'][1]=cell('');return r
def tok(s,x,y):
    return dict(text=s,score=1,box=[x-10,y-7,x+10,y+7])
def page(n=1,sm=True):
    tx=[row(2,'03.11','가상점포',1011,1,1011),row(3,'03.11','가상점포',1011,1,1011),
        row(4,'03.11','가상점포',-1011,0,0),row(5,'03.11','할인 예시',0,-9,0),row(6,'03.12','연회비',0,0,0,76)]
    tx.append(summary(7,'총 합계',3,2022,76))
    toks=[tok('총 결제금액',130,100),tok('2,098',450,100),tok('결제 상세 내역',190,230),
          tok('이용일',125,290),tok('가맹점',325,290),tok('결제',720,290),tok('수수료',880,290)]
    if sm:toks.append(tok('청구연월:2031-04',250,30))
    return {'page':n,'width':1000,'height':1400,'tokens':toks,'_grid_rows':tx}
class Hyundai(unittest.TestCase):
    def test_reference_checks_scope(self):
        r=parse({'verified_segments':[dict(start_page=1,statement_month='2031-04',transaction_year=2031,attestation=True)],'pages':[page()]});self.assertFalse(r['errors'],r['errors'])
        self.assertEqual(len(r['rows']),5);self.assertEqual(len(r['checks']),7)
        self.assertEqual(r['rows'][2]['original_amount'],-1011)
        self.assertEqual(r['rows'][2]['billed_principal'],0)
        self.assertEqual(r['rows'][3]['type'],'할인')
        self.assertEqual(r['rows'][4]['billed_amount'],76)
        self.assertEqual(r['rows'][0]['merchant'],r['rows'][1]['merchant'])
    def test_date_source_no_current_year_guess(self):
        r=parse({'pages':[page(sm=False)]});self.assertEqual(r['rows'][0]['date'],'03-11');self.assertIsNone(r['rows'][0]['statement_month']);self.assertTrue(r['errors'])
    def test_both_zero_still_needs_explicit_numeric_cell(self):
        p=page();p['_grid_rows'][2]['cells'][8]=cell('');r=parse({'verified_segments':[dict(start_page=1,statement_month='2031-04',transaction_year=2031,attestation=True)],'pages':[p]})
        self.assertIsNone(r['rows'][2]['billed_amount']);self.assertTrue(r['errors'])
    def test_total_mismatch(self):
        p=page();p['_grid_rows'][-1]['cells'][8]=cell(2023);r=parse({'verified_segments':[dict(start_page=1,statement_month='2031-04',transaction_year=2031,attestation=True)],'pages':[p]})
        self.assertTrue(any(not c['ok'] for c in r['checks']))
    def test_duplicate_month_block_not_discarded(self):
        r=parse({'verified_segments':[dict(start_page=1,statement_month='2031-04',transaction_year=2031,attestation=True)],'pages':[page(),page(2)]});self.assertEqual(len(r['rows']),10);self.assertTrue(any('중복' in s for s in r['errors']))
    def test_amount_text_not_id_or_approval(self):
        self.assertIsNone(number('5.678'));self.assertIsNone(number('(1,111)'))
        v,issue=_v({'primary':['5,678'],'secondary':[('5.678',.99)]},'number');self.assertEqual(v,5678);self.assertTrue(issue)
        self.assertEqual(_v({'primary':['-101'],'secondary':[('101',1.)]},'number')[0],None)
    def test_unknown_page(self):
        p=page(2);p['tokens']=[];r=parse({'verified_segments':[dict(start_page=1,statement_month='2031-04',transaction_year=2031,attestation=True)],'pages':[page(),p]});self.assertIn('2쪽',','.join(r['errors']))
    def test_mismatched_headers(self):
        p=page();p['tokens'][3]['box']=p['tokens'][6]['box'];r=parse({'verified_segments':[dict(start_page=1,statement_month='2031-04',transaction_year=2031,attestation=True)],'pages':[p]});self.assertTrue(any('열 제목' in x for x in r['errors']))
    def test_missing_terminal(self):
        p=page();p['_grid_rows'].pop();r=parse({'verified_segments':[dict(start_page=1,statement_month='2031-04',transaction_year=2031,attestation=True)],'pages':[p]});self.assertTrue(any('종결' in e for e in r['errors']))
    def test_explicit_printed_pagination(self):
        p=page();p['tokens'].append(tok('[1/2]PAGE',850,1350))
        self.assertTrue(any('쪽번호' in e for e in parse({'verified_segments':[dict(start_page=1,statement_month='2031-04',transaction_year=2031,attestation=True)],'pages':[p]})['errors']))
    def test_installment_not_page_number(self):
        p=page();p['tokens'].append(tok('1/12',450,500))
        self.assertFalse(parse({'verified_segments':[dict(start_page=1,statement_month='2031-04',transaction_year=2031,attestation=True)],'pages':[p]})['errors'])
    def test_printed_page_jump(self):
        p=page();p['tokens'].append(tok('[1/3]PAGE',850,1350))
        q=page(2);q['tokens'].append(tok('[3/3]PAGE',850,1350))
        self.assertTrue(any('쪽번호' in e for e in parse({'verified_segments':[dict(start_page=1,statement_month='2031-04',transaction_year=2031,attestation=True)],'pages':[p,q]})['errors']))
    def test_explicit_user_period_and_year_are_labelled(self):
        r=parse({'verified_segments':[dict(start_page=1,statement_month='2031-04',transaction_year=2031,attestation=True)],'pages':[page(sm=False)]})
        self.assertFalse(r['errors'],r['errors'])
        self.assertEqual(r['rows'][0]['date'],'2031-03-11')
        self.assertEqual(r['rows'][0]['period_source'],'user')
        self.assertEqual(r['rows'][0]['date_source'],'user')
        self.assertIn('사용자 직접 확인',r['rows'][0]['note'])
    def test_missing_or_false_attestation(self):
        for v in (False,None,'true',1):
            r=parse({'verified_segments':[dict(start_page=1,statement_month='2031-04',transaction_year=2031,attestation=v)],'pages':[page(sm=False)]})
            self.assertTrue(r['errors']);self.assertIsNone(r['rows'][0]['statement_month'])
    def test_user_conflict_never_overwrites_print(self):
        r=parse({'verified_segments':[dict(start_page=1,statement_month='2031-05',transaction_year=2031,attestation=True)],'pages':[page()]})
        self.assertTrue(any('충돌' in e for e in r['errors']))
        self.assertEqual(r['rows'][0]['statement_month'],'2031-04')
    def test_duplicate_or_unused_segment_rejected(self):
        v=dict(start_page=1,statement_month='2031-04',transaction_year=2031,attestation=True)
        self.assertTrue(parse({'verified_segments':[v,v],'pages':[page()]})['errors'])
        v=dict(v,start_page=2)
        self.assertTrue(parse({'verified_segments':[v],'pages':[page(),page(2)]})['errors'])
    def test_year_boundary_and_future(self):
        p=page(sm=False);p['_grid_rows'][0]['cells'][0]=cell('12.31')
        v=dict(start_page=1,statement_month='2032-01',transaction_year=2031,attestation=True)
        r=parse({'verified_segments':[v],'pages':[p]})
        self.assertEqual(r['rows'][0]['date'],'2031-12-31')
        v['transaction_year']=2033
        self.assertTrue(any('충돌' in e or '이후' in e for e in parse({'verified_segments':[v],'pages':[p]})['errors']))
    def test_full_printed_date_is_not_rewritten(self):
        p=page(sm=False);p['_grid_rows'][0]['cells'][0]=cell('2030.12.31')
        v=dict(start_page=1,statement_month='2032-01',transaction_year=2031,attestation=True)
        r=parse({'verified_segments':[v],'pages':[p]})
        self.assertEqual(r['rows'][0]['date'],'2030-12-31')
        self.assertEqual(r['rows'][0]['date_source'],'printed')
    def test_legacy_global_year_rejected(self):
        self.assertTrue(parse({'year':2031,'pages':[page()]})['errors'])
    def test_field_issue_localizes_dual_fee_conflict(self):
        p=page();p['_grid_rows'][1]['cells'][10]={'primary':['0'],'secondary':[('1',.99)]}
        v=dict(start_page=1,statement_month='2031-04',transaction_year=2031,attestation=True)
        r=parse({'verified_segments':[v],'pages':[p]})
        self.assertEqual(r['rows'][0]['field_issues'],{})
        self.assertIn('fee',r['rows'][1]['field_issues'])
        self.assertIn('billed_amount',r['rows'][1]['field_issues'])
        self.assertNotIn('merchant',r['rows'][1]['field_issues'])
        self.assertEqual(r['rows'][1]['confirmed_blank_fields'],[])
    def test_dates(self):
        self.assertIsNone(_date('02.30'));self.assertIsNone(_date('13.01'));self.assertEqual(_date('2032.02.29'),'2032-02-29')
    def test_merchant_literal_subtotal_word_preserved(self):
        p=page();p['_grid_rows'][0]['cells'][2]=cell('소계 4건 가상점');r=parse({'verified_segments':[dict(start_page=1,statement_month='2031-04',transaction_year=2031,attestation=True)],'pages':[p]});self.assertEqual(len(r['rows']),5)
if __name__=='__main__':unittest.main()
