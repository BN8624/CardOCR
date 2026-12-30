"""Synthetic-only H1 installment original-year guard."""
import unittest,copy,sys,importlib.util
from pathlib import Path
from test_nh_parser import fixture as explicit_fixture
def fixture():
 d=explicit_fixture()
 for t in d['pages'][1]['tokens']:
  if t['text']=='2032-02-01': t['text']='02/01'
 return d
from nh_parser import date_in_statement,parse,printed_date_parts,split_left
class Year(unittest.TestCase):
 def test_audit(self):
  self.assertIsNone(date_in_statement('03/12','2026-04',['2026-02-16','2026-03-15'],(12,12)))
  self.assertIsNone(date_in_statement('03/03','2032-03',['2032-02-07','2032-03-06'],(12,12)))
 def test_all_installment(self):
  for inst in [(1,1),(12,12),(12,6),(4,2),(24,1)]:
   self.assertIsNone(date_in_statement('02/10','2032-03',['2032-02-07','2032-03-06'],inst))
 def test_full_year_preserved(self):
  p=['2032-02-07','2032-03-06']
  self.assertEqual(date_in_statement('2031-03-03','2032-03',p,(12,12)),'2031-03-03')
  self.assertEqual(date_in_statement('2032-02-01','2032-03',p,(4,2)),'2032-02-01')
  self.assertIsNone(date_in_statement('2032-04-01','2032-03',p,(1,1)))
  self.assertIsNone(date_in_statement('2032-02-01','2032-03',p,None))
 def test_one_time_year(self):
  p=['2031-12-15','2032-01-14']
  self.assertEqual(date_in_statement('12/31','2032-01',p,None),'2031-12-31')
  self.assertEqual(date_in_statement('01/01','2032-01',p,None),'2032-01-01')
  self.assertIsNone(date_in_statement('12/01','2032-01',p,None))
  self.assertIsNone(date_in_statement('01/01','2032-01',['2030-01-01','2032-01-14'],None))
 def test_invalid_calendar(self):
  self.assertIsNone(date_in_statement('02/29','2031-03',['2031-02-01','2031-03-06'],None))
  self.assertEqual(date_in_statement('02/29','2032-03',['2032-02-01','2032-03-06'],None),'2032-02-29')
 def test_raw_evidence(self):
  self.assertNotEqual(printed_date_parts('02/10'),printed_date_parts('2032-02-10'))
  self.assertEqual(printed_date_parts('02/10'),(None,2,10))
  self.assertEqual(split_left('2031-03-03 가상점포'),('2031-03-03','가상점포'))
 def test_parser_unknown_date_review(self):
  r=parse(fixture())
  self.assertEqual(len(r['rows']),2)
  self.assertIsNone(r['rows'][0]['date']);self.assertEqual(r['rows'][0]['original_date'],'02/01')
  self.assertTrue(r['rows'][0]['field_issues']['date']);self.assertEqual(r['rows'][1]['date'],'2032-03-03')
  self.assertTrue(r['errors']);self.assertTrue(all(x['ok'] for x in r['checks']))
 def test_parser_explicit_year(self):
  d=fixture()
  for t in d['pages'][1]['tokens']:
   if t['text']=='02/01':t['text']='2032-02-01'
  r=parse(d)
  self.assertEqual(r['rows'][0]['date'],'2032-02-01');self.assertFalse(r['errors'])
 def test_parser_bad_install_not_one_time(self):
  d=fixture()
  for t in d['pages'][1]['tokens']:
   if t['text']=='02/01':t['text']='02/10'
   elif t['text']=='4/2':t['text']='4/'
  self.assertIsNone(parse(d)['rows'][0]['date'])
 def test_secondary_missing_year_cannot_confirm_full(self):
  import types
  from unittest.mock import patch
  d=fixture();d['pages'][1]['image_path']='synthetic-test-only'
  for t in d['pages'][1]['tokens']:
   if t['text']=='02/01':t['text']='2032-02-01'
  def measure(pg,info,bounds,top,end,eng):
   reads=[]
   for ix,(_,_,c) in enumerate(info):
    r={k:(c[k],1.0) for k in ('merchant','original','principal','fee','day')}
    if ix==0:r['day']=('02/01',.99)
    reads.append(r)
   return dict(readings=reads,printed_rows=len(info),centers=[x[0] for x in info])
  with patch.dict(sys.modules,{'nh_refine':types.SimpleNamespace(measure=measure),'ocr_worker':types.SimpleNamespace(make_engine=lambda _:None)}):
   r=parse(d)
  self.assertIsNone(r['rows'][0]['date']);self.assertTrue(r['rows'][0]['field_issues']['date'])
 def test_repeated_partial_ocr_does_not_decide_year(self):
  import types
  from unittest.mock import patch
  d=fixture();d['pages'][1]['image_path']='synthetic-test-only'
  def measure(pg,info,bounds,top,end,eng):
   reads=[{k:(c[k],1.0) for k in ('merchant','original','principal','fee','day')} for _,_,c in info]
   return dict(readings=reads,printed_rows=len(info),centers=[x[0] for x in info])
  with patch.dict(sys.modules,{'nh_refine':types.SimpleNamespace(measure=measure),'ocr_worker':types.SimpleNamespace(make_engine=lambda _:None)}):
   r=parse(d)
  self.assertIsNone(r['rows'][0]['date']);self.assertTrue(r['rows'][0]['field_issues']['date'])
if __name__=='__main__':unittest.main()
