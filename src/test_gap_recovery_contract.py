"""Pure synthetic gap and page-scope proof contracts; no financial files."""
import unittest
from gap_recovery import checked_pages,finish

def good(n):return {'page':n,'width':100,'height':100,'tokens':[{'text':'synthetic','box':[1,1,2,2],'score':1}]}
def bad(n):return {'page':n,'width':100,'height':100,'tokens':[],'page_error':'empty_ocr'}
class GapContracts(unittest.TestCase):
 def test_page_numbers_and_missing_values(self):
  pages=[good(1),bad(2),good(3)];p,b=checked_pages({'schema':1,'pages':pages});self.assertEqual(set(b),{2})
  r=finish({'rows':[],'checks':[{'candidate_scope_verified':True}],'covered_pages':[1,3],'excluded_pages':[]},p,b)
  self.assertEqual(r['source_page_count'],3);self.assertEqual([x['page'] for x in r['unread_pages']],[2]);self.assertFalse(r['checks'][0]['candidate_scope_verified'])
 def test_never_exclude_failed_as_information_page(self):
  pages=[good(1),bad(2)];p,b=checked_pages({'schema':1,'pages':pages})
  with self.assertRaises(ValueError):finish({'covered_pages':[1],'excluded_pages':[{'page':2,'reason':'fake'}]},p,b)
 def test_gap_invalidates_maximum_date_not_explicit_date(self):
  row={'date':'2032-01-01','date_source':'policy_latest_printed','date_role':'ancillary_policy','policy_evidence_date':'2032-01-01','date_blank_verified':True}
  explicit={'date':'2032-02-01','date_source':'policy_period_end'}
  r=finish({'rows':[row,explicit],'covered_pages':[1],'excluded_pages':[]},[good(1),bad(2)],{2:'unread'})
  self.assertIsNone(row['date']);self.assertIn('date',row['field_issues']);self.assertEqual(explicit['date'],'2032-02-01')
 def test_page_error_and_token_conflict_is_fatal(self):
  x=good(1);x['page_error']='empty_ocr'
  with self.assertRaises(ValueError):checked_pages({'schema':1,'pages':[x]})
 def test_no_renumbering_after_gap(self):
  with self.assertRaises(ValueError):checked_pages({'schema':1,'pages':[bad(1),good(3)]})
if __name__=='__main__':unittest.main()
