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
    def test_mmdd_unconfirmed_review_hint_only(self):
        from hyundai_compact import _printed_mmdd_candidate
        for raw in ('12.09 본인 현대카드','02/29본인현대카드(구)하이패','01-01'):
            self.assertIsNotNone(_printed_mmdd_candidate(raw))
        for raw in ('O2.09 본인가상','12.0O 본인가상','12.1O 본인가상','12.10O 본인가상',
                    '12.1 본인가상','12.10 0 본인가상','12.10 12.11 본인가상','12.10 본인 12.11','12.10 본인0','12.10 본인현대카드 12.11','12.10 본인\t현대카드','02.30 본인가상',
                    '13.01 본인가상','01.00 본인가상','2032.01.01 본인가상'):
            self.assertIsNone(_printed_mmdd_candidate(raw),raw)
        d=sample()
        for t in d['pages'][0]['tokens']:
            if t['text'].startswith('2031.'):
                t['text']='01.01 본인 현대카드'
        r=parse(d);self.assertEqual(len(r['rows']),2)
        for row in r['rows']:
            self.assertEqual(row['date'],'01-01');self.assertIsNone(row['date_source'])
            self.assertNotIn('date',row.get('confirmed_fields',[]))
            self.assertIn('압축형 원본 셀 독립 재판독 미완',row['field_issues']['date'])
            self.assertTrue(any('미확정 OCR 월일 후보: 01.01' in x for x in row['field_issues']['date']))
        self.assertTrue(r['errors'])
        # A competing OCR token on the same physical row remains unresolved.
        d['pages'][0]['tokens'].append(tok('01.02 본인현대카드',.10,.12,.09))
        conflict=parse(d);self.assertEqual(len(conflict['rows']),1);self.assertTrue(conflict['errors'])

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
    @staticmethod
    def _split(p,i,gap=0):
        t=p['tokens'][i];a,b=t['text'].split(' ',1)
        x,y,X,Y=t['box'];m=(x+X)/2
        p['tokens'][i:i+1]=[dict(t,text=a,box=[x,y,m-gap/2,Y]),
                             dict(t,text=b,box=[m+gap/2,y,X,Y])]

    def test_split_headers_preserve_diagnostic_rows_and_controls(self):
        import random
        baseline=parse(sample())
        for indices,gap,shuffle in [([2],0,False),([5],0,False),([8],0,False),
                                    ([8,5,2],0,False),([8,5,2],0,True),([2],8,False)]:
            with self.subTest(indices=indices,gap=gap,shuffle=shuffle):
                d=sample();p=d['pages'][0]
                for i in indices:self._split(p,i,gap)
                if shuffle:random.Random(17).shuffle(p['tokens'])
                self.assertTrue(match(d));r=parse(d)
                self.assertEqual(r['rows'],baseline['rows'])
                self.assertEqual(r['checks'],baseline['checks'])
                self.assertEqual(r['errors'],baseline['errors'])
                self.assertTrue(r['errors'])

    def test_split_header_rejects_ambiguous_invalid_fragments(self):
        from copy import deepcopy
        for case in ('wide_gap','different_band','overlap','missing','duplicate','mimic','intervening'):
            with self.subTest(case=case):
                d=sample();p=d['pages'][0]
                self._split(p,2,15 if case=='wide_gap' else (-4 if case=='overlap' else 0))
                if case=='different_band':
                    p['tokens'][3]['box'][1]+=10;p['tokens'][3]['box'][3]+=10
                if case=='missing':p['tokens'].pop(9)
                if case=='duplicate':p['tokens'].append(deepcopy(p['tokens'][9]))
                if case=='mimic':
                    t=p['tokens'].pop(9);t['box'][1]+=100;t['box'][3]+=100;p['tokens'].append(t)
                if case=='intervening':
                    self._split(p,6)
                    # The third token sits between the left fragments.
                    p['tokens'].append(tok('X',.099,.08,.001))
                self.assertIsNone(header(p))
                self.assertFalse(match(d))
                self.assertFalse(parse(d)['rows'])

if __name__=='__main__':unittest.main()
