"""Synthetic actual raster projection, OCR token injection only."""
import unittest
from unittest.mock import patch
from test_shinhan_kb import synthetic_sh
from test_shinhan_subtotal_faint_fee import SyntheticRaster
import shinhan_parser as sh

def parse(d):
    with patch.object(sh,'Table',SyntheticRaster):
        return sh.parse(d)

def missing(alias=True):
    d=synthetic_sh()
    p=d['pages'][0]
    p['tokens']=[t for t in p['tokens'] if t['text']!='32.05.01' and
        (alias or not (t['text'].endswith('123') and abs(sum(t['box'][1::2])/2000-.135)<.002))]
    return d

class UndatedPurchase(unittest.TestCase):
    def test_preserve_row_not_date(self):
        r=parse(missing())
        self.assertEqual(len(r['rows']),2)
        a,b=r['rows']
        self.assertEqual([a['billed_principal'],b['billed_principal']],[200,100])
        self.assertIsNone(a['date'])
        self.assertIn('date',a['field_issues'])
        self.assertFalse(a['date_blank_eligible'])
        self.assertTrue(r['errors'])
        self.assertTrue(all(x['ok'] for x in r['checks']))
        self.assertTrue(r['physical_witness'][0]['ok'])
    def test_core_review_preserves_amount_but_not_date(self):
        import tempfile
        from pathlib import Path
        from openpyxl import load_workbook
        from test_audit7_core_entry import CORE,run_core
        if not CORE.is_file():self.skipTest('Rust CLI not built')
        r=parse(missing());r.update(schema=1,source_page_count=1)
        with tempfile.TemporaryDirectory() as td:
            rc,summary,out=run_core(CORE,r,Path(td),'normal')
            self.assertEqual(rc,2);self.assertFalse(out.exists())
            rc,summary,out=run_core(CORE,r,Path(td),'review',review=True)
            self.assertEqual(rc,2);self.assertTrue(summary['review_saved'])
            w=load_workbook(summary['output'])
            sheet=w.worksheets[0]
            self.assertIsNone(sheet['C2'].value)
            self.assertEqual(sheet['L2'].value,200)
            self.assertEqual(sheet['L3'].value,100)
            w.close()

    def test_no_alias_or_tokens_only(self):
        self.assertEqual(len(parse(missing(False))['rows']),1)
        self.assertEqual(len(sh.parse(missing())['rows']),1)
    def test_existing_complete_rows(self):
        r=parse(synthetic_sh())
        self.assertEqual(len(r['rows']),2)
        self.assertEqual([x['date'] for x in r['rows']],['2032-05-01','2032-05-02'])
        self.assertEqual([x['billed_principal'] for x in r['rows']],[200,100])
        self.assertFalse(r['errors'])
    def test_conflicting_reread_keeps_review(self):
        d=missing()
        d['pages'][0]['bad_read']=(.135,'principal','201')
        r=parse(d)
        self.assertEqual(len(r['rows']),2)
        self.assertIn('billed_principal',r['rows'][0]['field_issues'])
        self.assertTrue(r['errors'])

if __name__=='__main__':unittest.main()
