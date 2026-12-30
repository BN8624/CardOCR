"""Synthetic compact Hyundai table; no historical document values."""
import unittest
from hyundai_compact import header,match,parse

def tok(s,x,y,width=.04):
    return dict(text=str(s),score=.99,box=[1000*(x-width/2),1000*(y-.003),1000*(x+width/2),1000*(y+.003)])
def sample(amount=300,count=2):
    ts=[tok('현대카드',.1,.02),tok('결제 상세내역',.1,.04),
        tok('이용일 이용카드',.10,.08,.08),tok('이용가맹점',.25,.08,.07),
        tok('이용금액',.49,.08,.05),tok('할부/회차 적립/할인율(%)',.58,.08,.13),
        tok('예상적립/할인',.69,.08,.07),tok('결제원금',.78,.08,.05),
        tok('결제후잔액 수수료(이자)',.88,.08,.13)]
    for y,m,v in [(0.12,'가상점포가',100),(0.14,'가상점포나',200)]:
        ts += [tok('2031.01.01 가상카드',.10,y,.09),tok(m,.25,y,.06),
               tok(v,.49,y),tok(1,.71,y),tok(v,.78,y)]
    ts += [tok('총합계',.16,.2),tok(f'{count}건',.25,.2),tok(amount,.78,.2)]
    return {'schema':1,'pages':[{'page':1,'width':1000,'height':1000,'tokens':ts}]}

class CompactTests(unittest.TestCase):
    def test_structural_positive_diagnostic(self):
        d=sample();self.assertTrue(match(d));r=parse(d)
        self.assertEqual(len(r['rows']),2)
        self.assertEqual(len(r['checks']),2)
        self.assertTrue(all(x['ok'] for x in r['checks']))
        self.assertTrue(all(x['fee'] is None and x['statement_month'] is None for x in r['rows']))
        self.assertTrue(r['errors']) # no independent crop/reference for normal save
    def test_mismatched_total_and_count(self):
        r=parse(sample(amount=301,count=3))
        self.assertEqual(sum(not x['ok'] for x in r['checks']),2)
    def test_truncated_total(self):
        d=sample();d['pages'][0]['tokens']=d['pages'][0]['tokens'][:-3]
        self.assertTrue(any('총합계' in x for x in parse(d)['errors']))
    def test_repeated_summary_and_rows(self):
        from copy import deepcopy
        d=sample();q=deepcopy(d['pages'][0]);q['page']=2;d['pages'].append(q)
        self.assertTrue(any('중복' in x for x in parse(d)['errors']))
    def test_user_segment_provenance(self):
        d=sample()
        for x in d['pages'][0]['tokens']:
            if str(x['text']).startswith('2031.'):x['text']=x['text'][5:]
        d['verified_segments']=[dict(start_page=1,statement_month='2031-02',transaction_year=2031,attestation=True)]
        r=parse(d);self.assertEqual(r['rows'][0]['date_source'],'user');self.assertEqual(r['rows'][0]['period_source'],'user')
        self.assertTrue(r['errors'])
    def test_signed_rows_are_counted_as_rows_not_silently_excluded(self):
        d=sample(count=1)
        for t in d['pages'][0]['tokens']:
            if t['text']=='100':t['text']='-100'
        r=parse(d);self.assertTrue(any(c.get('metric')=='rows' and not c['ok'] for c in r['checks']))
    def test_mixed_header_conflict(self):
        from copy import deepcopy
        d=sample();q=deepcopy(d['pages'][0]);q['page']=2;q['tokens'].pop(8);d['pages'].insert(0,q)
        self.assertTrue(match(d));r=parse(d)
        self.assertTrue(any('섞였' in x for x in r['errors']))
    def test_same_transaction_twice_not_deleted(self):
        d=sample()
        for t in d['pages'][0]['tokens']:
            if t['text']=='가상점포나':t['text']='가상점포가'
            elif t['text']=='200':t['text']='100'
        self.assertEqual(len(parse(d)['rows']),2)
    def test_header_incomplete_not_selected(self):
        d=sample();d['pages'][0]['tokens'].pop(8)
        self.assertFalse(match(d))
    def test_merchant_with_total_word_is_preserved(self):
        d=sample();next(x for x in d['pages'][0]['tokens'] if x['text']=='가상점포가')['text']='가상합계상점'
        self.assertEqual(len(parse(d)['rows']),2)
if __name__=='__main__':unittest.main()
