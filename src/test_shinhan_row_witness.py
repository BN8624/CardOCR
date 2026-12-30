import unittest
from shinhan_row_witness import physical_bands,match_positions,inventory_ids
class Witness(unittest.TestCase):
 def test_genuine_repeated_values_separate_position(self):
  p,_=physical_bands({'date':[.1,.12],'principal':[.1,.12],'merchant':[.1,.12]})
  self.assertTrue(match_positions(p,[.1,.12])['ok'])
 def test_equal_count_sum_missing_zero_plus_extra_date(self):
  p,_=physical_bands({'date':[.1,.14],'principal':[.1,.12],'merchant':[.1,.12]})
  r=match_positions(p,[.1,.14]);self.assertFalse(r['ok']);self.assertEqual((r['missing'],r['extra']),(1,1))
 def test_equal_amount_duplicated_one_omits_other(self):
  r=match_positions([.1,.12],[.1,.1]);self.assertFalse(r['ok']);self.assertGreater(r['ambiguous'],0)
 def test_missing_merchant_keeps_physical_row(self):
  p,_=physical_bands({'date':[.1,.12],'principal':[.1,.12],'merchant':[.1]})
  self.assertEqual(len(p),2)
 def test_fee_date_absent_included(self):
  p,_=physical_bands({'date':[.1],'principal':[.1,.12],'merchant':[.1,.12]})
  self.assertTrue(match_positions(p,[.1,.12])['ok'])
 def test_multiline_merchant_only_not_transaction(self):
  p,a=physical_bands({'date':[.1,.12],'principal':[.1,.12],'merchant':[.1,.11,.12]})
  self.assertEqual(len(p),2);self.assertTrue(a) # possible continuation needs review
 def test_inventory_independent_of_output(self):
  p=[.1,.12]
  ids,links=inventory_ids(3,1000,p,[.1,.14])
  self.assertEqual(ids,['p3:y100','p3:y120'])
  self.assertEqual(links,['p3:y100',None])
 def test_duplicate_links_are_not_removed(self):
  ids,links=inventory_ids(1,1000,[.1,.12],[.1,.1])
  self.assertEqual(ids,['p1:y100','p1:y120'])
  self.assertEqual(links,['p1:y100','p1:y100'])
if __name__=='__main__':unittest.main()
