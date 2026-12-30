import unittest
from copy import deepcopy
from shinhan_parser import parse
from test_shinhan_kb import synthetic_sh
from fee_date_policy import apply_blank_adjustment_dates

class DateCases(unittest.TestCase):
 def test_window(self):
  for date,inst,neg,expected in [
   ('32.05.02',False,False,False),('32.03.02',False,False,True),
   ('32.05.15',False,False,True),('32.03.02',True,False,False),
   ('32.03.02',False,True,False),('32.06.01',True,False,True)]:
   d=synthetic_sh();t=d['pages'][0]['tokens']
   for z in t:
    if z['text']=='32.05.01':z['text']=date
    if z['text']=='3/1' and not inst:z['text']=''
    if z['text']=='200' and neg:z['text']='-200'
   t[:]=[z for z in t if z['text']]
   r=parse(d); self.assertEqual(len(r['rows']),2)
   first=r['rows'][0];self.assertEqual('date' in first['field_issues'],expected,(date,inst,neg,first['field_issues']))
   if expected:self.assertIsNone(first.get('date_source'));self.assertFalse(first.get('date_blank_eligible'))
 def test_scope(self):
  d=synthetic_sh();p=deepcopy(d['pages'][0]);p['page']=2
  for t in p['tokens']:
   if '2032. 04. 15' in t['text']:t['text']=t['text'].replace('2032. 04. 15 ~ 2032. 05. 14','2032. 06. 15 ~ 2032. 07. 14')
  d['pages'].append(p);r=parse(d)
  self.assertEqual(['date' in x['field_issues'] for x in r['rows'] if x['page']==2],[False,True])
  self.assertTrue(all('date' not in x['field_issues'] for x in r['rows'] if x['page']==1))
if __name__=='__main__':unittest.main()
