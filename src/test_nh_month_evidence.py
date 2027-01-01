import copy, importlib.util, os, unittest
from pathlib import Path
from nh_parser import parse
from test_nh_parser import fixture, token
# Optional direct before/after comparator. Integrated regression runs require
# only this file, nh_parser.py and the existing synthetic fixture.
old=None
if os.environ.get("CARDOCR_NH_AUDIT_BASE"):
 spec=importlib.util.spec_from_file_location("old_nh_parser",Path(os.environ["CARDOCR_NH_AUDIT_BASE"])/"nh_parser.py")
 old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
FIELDS={"statement_month_basis","printed_statement_month","payment_month","usage_period_end_month"}
def strip_new(result):
 r=copy.deepcopy(result)
 for row in r['rows']:
  for key in FIELDS:row.pop(key,None)
 return r
def replace(d, page, old_str,new_str):
 items=[t for t in d['pages'][page]['tokens'] if old_str in t['text']]
 assert len(items)==1,(old_str,len(items))
 items[0]['text']=new_str
def check_pair(row,basis,printed,payment,period):
 return tuple(row[x] for x in ("statement_month_basis","printed_statement_month","payment_month","usage_period_end_month"))==(basis,printed,payment,period)
def split_fixture():
 d=fixture()
 p=d['pages'][1]
 q=copy.deepcopy(p)
 p['tokens']=[t for t in p['tokens'] if t['box'][1]<200 or t['box'][1]>900]
 replace(d,0,"[1/2]","[1/3]PAGE")
 replace(d,1,"[2/2]","[2/3]PAGE")
 q['page']=3
 q['tokens']=[t for t in q['tokens'] if '이용기간' not in t['text'] and not (100<t['box'][1]<200)]
 q['tokens'][-1]['text']='[3/3]PAGE'
 d['pages'].append(q)
 # Actual row on page3, not inherited dates or newly fabricated amount:
 for t in copy.deepcopy(fixture()['pages'][1]['tokens']):
  if 100<t['box'][1]<200:q['tokens'].append(t)
 for t in q['tokens']:
  if 200<t['box'][1]<300:
   if t['text']=='85':t['text']='170'
   if t['text']=='9':t['text']='18'
 replace(d,0,'94원','188원')
 return d

class MonthEvidence(unittest.TestCase):
 def baseline(self,d):
  r=parse(d)
  if old is not None:self.assertEqual(strip_new(r),old.parse(d))
  return r
 def test_title_only_not_full_printed_ym(self):
  r=self.baseline(fixture());self.assertFalse(r['errors'])
  self.assertTrue(all(check_pair(x,'payment_date',None,'2032-03','2032-03') for x in r['rows']))
 def test_explicit_title_year_and_month(self):
  d=fixture();replace(d,0,'이용대금명세서','2032년 3월 이용대금명세서')
  r=self.baseline(d);self.assertFalse(r['errors'])
  self.assertTrue(all(check_pair(x,'printed_statement','2032-03','2032-03','2032-03') for x in r['rows']))
 def test_period_end_different_from_payment(self):
  d=fixture()
  replace(d,1,'이용기간','이용기간 2032.02.01 ~ 2032.02.28')
  replace(d,1,'03/03','02/03')
  r=self.baseline(d);self.assertFalse(r['errors'])
  self.assertEqual(r['rows'][0]['statement_month'],'2032-03')
  self.assertTrue(all(check_pair(x,'payment_date',None,'2032-03','2032-02') for x in r['rows']))
 def test_two_independent_scopes(self):
  d=fixture();more=fixture(4)['pages'];more[0]['page']=3;more[1]['page']=4
  d['pages']+=more
  r=self.baseline(d);self.assertFalse(r['errors'])
  self.assertEqual([x['payment_month'] for x in r['rows']],['2032-03']*2+['2032-04']*2)
 def test_title_payment_conflict(self):
  d=fixture();replace(d,0,'이용대금명세서','2031년 3월 이용대금명세서')
  r=parse(d);self.assertTrue(r['errors'])
  self.assertTrue(all(check_pair(x,None,'2031-03','2032-03','2032-03') for x in r['rows']))
  if old is not None:self.assertEqual(r['checks'],old.parse(d)['checks'])
 def test_duplicate_payment_not_evidence(self):
  d=fixture();d['pages'][0]['tokens'].append(token('결제일 2032년 3월 19일',.2,.26))
  r=self.baseline(d);self.assertTrue(r['errors'])
  self.assertTrue(all(check_pair(x,None,None,None,'2032-03') for x in r['rows']))
 def test_invalid_payment_not_evidence(self):
  d=fixture();replace(d,0,'결제일','결제일 2032년 3월 32일')
  r=self.baseline(d);self.assertTrue(r['errors']);self.assertIsNone(r['rows'][0]['payment_month'])
 def test_duplicate_period_not_independent(self):
  d=fixture();d['pages'][1]['tokens'].append(token('이용기간 2032.02.01 ~ 2032.02.28',.6,.019))
  r=self.baseline(d);self.assertTrue(all(x['usage_period_end_month'] is None for x in r['rows']))
 def test_continuation_not_direct_period(self):
  d=split_fixture()
  r=self.baseline(d);self.assertFalse(r['errors'],r['errors'])
  self.assertEqual([x['usage_period_end_month'] for x in r['rows']],['2032-03']*2+[None]*2)
  self.assertEqual([x['payment_month'] for x in r['rows']],['2032-03']*4)
 def test_gap_or_wrong_footer_no_cover_inheritance(self):
  for mode in ('physical','footer'):
   with self.subTest(mode=mode):
    d=split_fixture()
    if mode=='physical':d['pages'][2]['page']=4
    else:replace(d,2,'[3/3]','[2/3]PAGE') # duplicate footer
    r=self.baseline(d)
    self.assertIsNone(r['rows'][-1]['payment_month'])
    self.assertIsNone(r['rows'][-1]['statement_month_basis'])
 def test_conflicting_printed_footer_withholds_inherited_year_only(self):
  d=split_fixture();good=parse(d)
  self.assertEqual(good['rows'][-1]['date'],'2032-03-03')
  replace(d,2,'[3/3]','[2/3]PAGE')
  r=parse(d);self.assertTrue(r['errors']);self.assertEqual(len(r['rows']),4)
  self.assertIsNone(r['rows'][-1]['date']);self.assertEqual(r['rows'][-1]['original_date'],'03/03')
  self.assertIn('date',r['rows'][-1]['field_issues'])
  self.assertEqual(r['rows'][-2]['date'],'2032-02-01')
  self.assertEqual(r['rows'][1]['date'],good['rows'][1]['date'])

 def test_weak_token_not_independent_evidence(self):
  d=fixture()
  for t in d['pages'][0]['tokens']:
   if '결제일' in t['text']:t['score']=.4
  r=self.baseline(d)
  self.assertTrue(all(x['payment_month'] is None and x['statement_month_basis'] is None for x in r['rows']))
 def test_invalid_reverse_period(self):
  d=fixture();replace(d,1,'이용기간','이용기간 2032.03.06 ~ 2032.02.01')
  r=self.baseline(d);self.assertTrue(r['errors']);self.assertIsNone(r['rows'][0]['usage_period_end_month'])
 def test_conflicting_detail_period_breaks_cover_evidence(self):
  d=split_fixture()
  d['pages'][2]['tokens'].append(token('이용기간 2032.01.01 ~ 2032.01.31',.6,.025))
  r=self.baseline(d)
  self.assertTrue(r['errors'])
  self.assertIsNone(r['rows'][-1]['payment_month'])
  self.assertEqual(r['rows'][-1]['usage_period_end_month'],'2032-01')
 def test_prior_issue_preserved(self):
  d=fixture();replace(d,1,'2032-02-01','02/01')
  r=self.baseline(d);self.assertTrue(r['errors']);self.assertIsNone(r['rows'][0]['date'])
 def test_orphan_does_not_get_month(self):
  d=fixture();d['pages']=d['pages'][1:]
  r=self.baseline(d);self.assertEqual(r['rows'],[]);self.assertTrue(r['errors'])
if __name__=='__main__':unittest.main()
