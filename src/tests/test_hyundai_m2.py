"""Synthetic-only single-sided cell candidate semantics."""
import unittest
from copy import deepcopy
from hyundai_parser import _v,_str,parse
from test_hyundai_parser import page
def cell(a,b,q=.99):
 return {'primary':[a] if a not in (None,'') else [],'secondary':[(b,q)] if b not in (None,'') else []}
class M2(unittest.TestCase):
 def test_numbers(self):
  for a,b,v,issue in [(None,'12,000',12000,True),('12,000',None,12000,True),('0','0',0,False),('100','100',100,False),('-100','100',None,True),('-100','-100',-100,False),('1,200','1.200',1200,True),(None,None,None,True),('O','0',0,True)]:
   val,why=_v(cell(a,b),'number');self.assertEqual(val,v);self.assertEqual(bool(why),issue)
 def test_dates_and_names(self):
  self.assertTrue(_v(cell(None,'2032-01-01'),'date')[1])
  self.assertEqual(_v(cell('2032-01-01','2032-01-01'),'date'),('2032-01-01',None))
  self.assertTrue(_str(cell(None,'가상점포'))[1]);self.assertTrue(_str(cell('가상점포',None))[1])
  self.assertEqual(_str(cell('가상 점포','가상점포')),('가상점포',''))
 def test_candidate_fields_not_silently_confirmed(self):
  v=dict(start_page=1,statement_month='2031-04',transaction_year=2031,attestation=True)
  for i,k in [(0,'date'),(2,'merchant'),(3,'original_amount'),(8,'billed_principal'),(10,'fee')]:
   p=page();p['_grid_rows'][0]['cells'][i]['primary']=[]
   r=parse({'pages':[p],'verified_segments':[v]})
   self.assertIn(k,r['rows'][0]['field_issues']);self.assertEqual(len(r['rows']),5)
   self.assertTrue(r['errors'])
if __name__=='__main__':unittest.main()
