import unittest,sys,copy
from pathlib import Path
from test_samsung_parser import demo,cells
from samsung_parser import parse
def make():
 d=demo();g=d['pages'][0]['samsung_grid'];w=[]
 for i,r in enumerate(g['rows']):
  if r['group'] in ('normal','inst'):
   r['physical_row_id']=f'row{i}';w.append({'physical_row_id':f'row{i}','group':r['group']})
  else:
   for k in ('fee','balance','points'):
    r.setdefault(k,{'text':'','ink':False,'optical_blank_verified':True})
 g.update(physical_row_witness=w,physical_separator_verified=True)
 return d
class Tests(unittest.TestCase):
 def test_clean(self):
  r=parse(make());self.assertEqual(r['errors'],[])
  self.assertEqual(r['physical_pages'][0]['row_ids'],[v['physical_row_id'] for v in r['rows']]);self.assertEqual(r['physical_required_pages'],[1])
  self.assertTrue(r['rows'][1]['physical_row_id']);self.assertEqual(r['rows'][1]['type'],'혜택차감')
 def test_no_proof_on_uncertain_grid(self):
  d=make();d['pages'][0]['samsung_grid']['physical_separator_verified']=False
  r=parse(d);self.assertTrue(r['errors']);self.assertEqual(r['physical_pages'],[]);self.assertEqual(r['physical_required_pages'],[1])
  self.assertTrue(all(v['physical_row_id'] is None for v in r['rows']))
 def test_valid_inventory_survives_parser_skip(self):
  d=make();g=d['pages'][0]['samsung_grid'];rs=g['rows']
  # Move a normal detail past its subtotal. The physical IDs still match
  # the input witness order, but the parser will reject this detail segment.
  row=rs.pop(2);rs.insert(4,row)
  g['physical_row_witness']=[{'physical_row_id':x['physical_row_id'],'group':x['group']} for x in rs if x.get('physical_row_id')]
  r=parse(d);self.assertTrue(r['errors'])
  self.assertEqual(r['physical_pages'][0]['row_ids'],[x['physical_row_id'] for x in g['physical_row_witness']])
  self.assertNotEqual(r['physical_pages'][0]['row_ids'],[x['physical_row_id'] for x in r['rows']])
 def test_omitted_zero(self):
  d=make();d['pages'][0]['samsung_grid']['rows'].pop(2);r=parse(d)
  self.assertTrue(any('1:1' in x for x in r['errors']))
 def test_unknown_fee_O(self):
  d=make();rs=d['pages'][0]['samsung_grid']['rows'];rs[0]['fee']={'text':'O','score':.99};rs[3]['fee']={'text':'0','score':.99}
  c=next(c for c in parse(d)['checks'] if 'normal_total fee' in c['name']);self.assertEqual(c['expected'],0);self.assertIsNone(c['actual']);self.assertFalse(c['ok'])
 def test_unconfirmed_printed_blank(self):
  d=make();d['pages'][0]['samsung_grid']['rows'][3].pop('points')
  c=next(c for c in parse(d)['checks'] if 'normal_total points' in c['name']);self.assertIsNone(c['expected']);self.assertFalse(c['ok'])
 def test_unconfirmed_detail_blank_both(self):
  d=make();d['pages'][0]['samsung_grid']['rows'][0].pop('points')
  c=next(c for c in parse(d)['checks'] if 'normal_total points' in c['name']);self.assertIsNone(c['expected']);self.assertIsNone(c['actual']);self.assertFalse(c['ok'])
 def test_cross_sign(self):
  d=make();d['pages'][0]['samsung_grid']['rows'][0]['original'].update(text='-8000',alt={'text':'8000','score':.98})
  r=parse(d);self.assertTrue(r['errors']);self.assertIn('original_amount',r['rows'][0]['field_issues'])
 def test_linked_proof_failed(self):
  d=make();d['pages'][0]['samsung_grid']['rows'][1].pop('date')
  c=next(c for c in parse(d)['checks'] if 'normal_total principal' in c['name']);self.assertEqual(c['expected'],7000);self.assertIsNone(c['actual']);self.assertFalse(c['ok'])
 def test_repeat_source_id_not_value(self):
  d=make();rs=d['pages'][0]['samsung_grid']['rows'];rs[2]['physical_row_id']=rs[0]['physical_row_id']
  self.assertTrue(any('1:1' in s for s in parse(d)['errors']))
if __name__=='__main__':unittest.main()
