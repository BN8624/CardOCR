"""Additional independent synthetic falsification; do not overclaim witness."""
import unittest
from shinhan_row_witness import physical_bands,match_positions
class Limits(unittest.TestCase):
 def test_single_principal_ambiguous(self):
  p,a=physical_bands({'date':[.1],'principal':[.1,.15],'merchant':[.1]})
  self.assertEqual(len(p),1);self.assertTrue(a)
 def test_close_rows_overlap_detected(self):
  p,a=physical_bands({'date':[.1,.103],'principal':[.1,.103],'merchant':[.1,.103]})
  self.assertEqual(len(p),1);self.assertTrue(a)
 def test_single_merchant_orphan_now_ambiguous(self):
  p,a=physical_bands({'date':[.1],'principal':[.1],'merchant':[.1,.15]})
  # This must not be presented as proof the second physical row did not exist.
  self.assertTrue(match_positions(p,[.1])['ok'])
  self.assertTrue(a)
 def test_all_lanes_faint_missed_unobservable(self):
  # The geometry inputs cannot distinguish one row from two when both
  # independent lanes and extraction completely miss the second.
  p,a=physical_bands({'date':[.1],'principal':[.1],'merchant':[.1]})
  self.assertTrue(match_positions(p,[.1])['ok'])
 def test_conservative_single_lane_orphan_gate(self):
  columns={'date':[.1],'principal':[.1],'merchant':[.1,.15]}
  p,a=physical_bands(columns)
  # A separate unresolved single-lane signal must be a document review,
  # unless an independently proved subtotal/continuation identifies it.
  unresolved=[(k,y) for k,ys in columns.items() for y in ys if not any(abs(y-v)<=.0045 for v in p)]
  self.assertIn(('merchant',.15),unresolved)
if __name__=='__main__':unittest.main()
