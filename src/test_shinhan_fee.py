import unittest
import shinhan_parser as sh
from test_shinhan_kb import token,row,synthetic_sh
def fake_fees():
 d=synthetic_sh();p=d['pages'][0]
 for t in p['tokens']:
  if t['text']=='2건':t['text']='4건'
  elif t['text']=='305원':t['text']='335원'
  if .23<t['box'][1]/1000<.28:
   t['box'][1]+=120;t['box'][3]+=120
   if t['text']=='300':t['text']='330'
 p['tokens']+=row([(.23,'일시불합계'),(.51,'300')],.20)
 p['tokens']+=row([(.23,'기본연회비'),(.51,'10')],.23)
 p['tokens']+=row([(.23,'서비스연회비가상'),(.51,'20')],.26)
 p['tokens']+=row([(.23,'연회비합계'),(.51,'30')],.29)
 return d
class Regression(unittest.TestCase):
 def test_fee(self):
  r=sh.parse(fake_fees())
  self.assertEqual(len(r['rows']),4)
  self.assertEqual([x['type'] for x in r['rows'][-2:]],['연회비','연회비'])
  self.assertTrue(all(x['date'] is None for x in r['rows'][-2:]))
  self.assertTrue(r['errors'])
  self.assertFalse(any(x['date_blank_verified'] for x in r['rows']))
 def test_nondated_merchant(self):
  d=fake_fees()
  for t in d['pages'][0]['tokens']:
   if t['text']=='서비스연회비가상':t['text']='서비스가상상점'
  r=sh.parse(d);self.assertEqual(len(r['rows']),2);self.assertTrue(r['errors'])
 def test_ink_is_not_blank(self):
  import numpy as np
  from types import SimpleNamespace
  tab=SimpleNamespace(ts=[],img=np.full((1000,1000),255,dtype=np.uint8),h=1000,w=1000)
  self.assertTrue(sh.raw_blank(tab,.1,(.05,.15)))
  tab.img[98:103,65:70]=220
  self.assertFalse(sh.raw_blank(tab,.1,(.05,.15)))
 def test_wrong_subtotal(self):
  d=fake_fees()
  for t in d['pages'][0]['tokens']:
   if t['text']=='30':t['text']='31'
  self.assertTrue(any('소계 원금' in e or '원금 불일치' in e for e in sh.parse(d)['errors']))
if __name__=='__main__':unittest.main()
