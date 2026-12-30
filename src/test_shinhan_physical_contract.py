import unittest
from test_shinhan_kb import synthetic_sh
from shinhan_parser import parse
from shinhan_row_witness import inventory_ids
class Contract(unittest.TestCase):
 def test_no_raw_source_never_synthesize(self):
  r=parse(synthetic_sh())
  self.assertEqual(r['physical_required_pages'],[1])
  self.assertFalse(r.get('physical_pages'))
  self.assertTrue(all(x.get('physical_row_id') is None for x in r['rows']))
  self.assertTrue(any('물리행 증거' in e for e in r['errors']))
 def test_unmatched_position_gets_no_id(self):
  ids,links=inventory_ids(2,1000,[.1,.12],[.10,.16])
  self.assertEqual(ids,['p2:y100','p2:y120']);self.assertEqual(links,['p2:y100',None])
 def test_two_matches_are_ambiguous(self):
  ids,links=inventory_ids(1,1000,[.1,.11],[.105])
  self.assertEqual(len(ids),2);self.assertEqual(links,[None])
if __name__=='__main__':unittest.main()
