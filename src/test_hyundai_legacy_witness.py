"""Synthetic witness linkage contract; geometry evidence is provided separately."""
import unittest
from unittest.mock import patch
from hyundai_legacy_attach import attach
class LegacyLink(unittest.TestCase):
 def test_independent_inventory_not_output_count(self):
  doc={'pages':[{'page':1,'height':1000}]};w=[{'id':'p1:a','top':.1,'bottom':.2},{'id':'p1:b','top':.2,'bottom':.3}]
  r={'rows':[{'page':1,'source_y':150}],'errors':[]}
  with patch('hyundai_legacy_attach.witness',return_value=w):attach(doc,r)
  self.assertEqual(r['physical_required_pages'],[1]);self.assertEqual(r['physical_pages'][0]['row_ids'],['p1:a','p1:b']);self.assertEqual(r['rows'][0]['physical_row_id'],'p1:a')
 def test_no_evidence_is_required_but_not_fabricated(self):
  d={'pages':[{'page':1,'height':1000}]};r={'rows':[],'errors':[]}
  with patch('hyundai_legacy_attach.witness',return_value=None):attach(d,r)
  self.assertEqual(r['physical_required_pages'],[1]);self.assertNotIn('physical_pages',r);self.assertTrue(r['errors'])
 def test_multi_page_unsupported_does_not_fabricate(self):
  d={'pages':[{'page':1},{'page':2}]};r={'rows':[]}
  attach(d,r);self.assertNotIn('physical_pages',r);self.assertTrue(r['warnings'])
if __name__=='__main__':unittest.main()
