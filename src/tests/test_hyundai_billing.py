import unittest
from copy import deepcopy
from hyundai_billing import parse,match
from hyundai_compact import match as compact
def tok(s,x,y):
    return dict(text=str(s),score=.99,box=[1000*(x-.02),1000*(y-.004),1000*(x+.02),1000*(y+.004)])
def page(n=1,cover=True,total=True,count=2,pay=300,fee=3):
    ts=[tok('이용대금명세서',.24,.12)] if cover else []
    ts += [tok(s,x,.55) for s,x in [('이용일',.111),('이용카드',.204),('이용가맹점',.327),('이용금액',.459),('회차',.54),('적립/할인율',.575),('예상적립',.625),('결제금액',.70),('결제 후 잔액',.795),('수수료(이자)',.879)]]
    for i,(m,v,f) in enumerate([('가상갑',100,1),('가상을',200,2)]):
        y=.58+.03*i
        ts += [tok(s,x,y) for s,x in [('2032.01.02',.111),('가상카드',.204),(m,.327),(v,.49),(1,.54),(2,.64),(v,.72),(0,.833),(f,.909)]]
    if total:ts += [tok('총합계',.30,.68),tok(str(count)+'건',.45,.68),tok(pay,.72,.68),tok(fee,.909,.68)]
    return dict(page=n,width=1000,height=1000,tokens=ts)
class Billing(unittest.TestCase):
    def test_structure_control_positive(self):
        d={'pages':[page()]};self.assertTrue(match(d));self.assertFalse(compact(d))
        r=parse(d);self.assertEqual(len(r['rows']),2);self.assertEqual(len(r['checks']),3)
        self.assertTrue(all(x['ok'] for x in r['checks']));self.assertTrue(r['errors'])
        self.assertTrue(all(x['billed_amount'] is None and x['installment_months'] is None for x in r['rows']))
    def test_totals_mismatch(self):
        r=parse({'pages':[page(count=1,pay=301,fee=4)]})
        self.assertEqual(sum(not x['ok'] for x in r['checks']),3)
    def test_missing_cover_not_selected(self):
        self.assertFalse(match({'pages':[page(cover=False)]}))
    def test_incomplete_heading_rejected(self):
        p=page();p['tokens']=[t for t in p['tokens'] if t['text']!='이용카드']
        self.assertFalse(match({'pages':[p]}))
    def test_missing_final_and_blank_fee_not_zero(self):
        p=page(total=False);p['tokens']=[t for t in p['tokens'] if not (t['text']=='1' and t['box'][0]>850)]
        r=parse({'pages':[p]});self.assertTrue(r['errors']);self.assertEqual(len(r['checks']),0);self.assertIsNone(r['rows'][0]['fee'])
    def test_same_transaction_retained(self):
        p=page();next(t for t in p['tokens'] if t['text']=='가상을')['text']='가상갑'
        self.assertEqual(len(parse({'pages':[p]})['rows']),2)
if __name__=='__main__':unittest.main()
