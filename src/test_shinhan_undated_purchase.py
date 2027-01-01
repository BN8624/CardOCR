"""Synthetic actual raster projection, OCR token injection only."""
import unittest
from unittest.mock import patch
from test_shinhan_kb import synthetic_sh,row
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
        import zipfile
        import xml.etree.ElementTree as ET
        from test_audit7_core_entry import CORE,run_core
        if not CORE.is_file():self.skipTest('Rust CLI not built')
        r=parse(missing());r.update(schema=1,source_page_count=1)
        with tempfile.TemporaryDirectory() as td:
            rc,summary,out=run_core(CORE,r,Path(td),'normal')
            self.assertEqual(rc,2);self.assertFalse(out.exists())
            rc,summary,out=run_core(CORE,r,Path(td),'review',review=True)
            self.assertEqual(rc,2);self.assertTrue(summary['review_saved'])
            with zipfile.ZipFile(summary['output']) as workbook:
                root=ET.fromstring(workbook.read('xl/worksheets/sheet1.xml'))
                ns={'x':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
                c=root.find('.//x:c[@r="C2"]',ns)
                self.assertTrue(c is None or (c.find('x:v',ns) is None and c.find('x:is',ns) is None))
                for address,expected in [('L2','200'),('L3','100')]:
                    cell=root.find(f'.//x:c[@r="{address}"]',ns)
                    self.assertIsNotNone(cell)
                    self.assertIn(cell.get('t'),(None,'n'))
                    self.assertEqual(cell.findtext('x:v',None,ns),expected)

    def test_undated_summary_with_alias_is_not_a_transaction(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from test_audit7_core_entry import CORE,run_core
        for name in ('소계','카드소계','일시불합계','카드총계'):
            with self.subTest(name=name):
                d=synthetic_sh()
                d['pages'][0]['tokens']+=row([(.14,'본인123'),(.23,name),(.51,'300')],.195)
                r=parse(d)
                self.assertEqual(len(r['rows']),2)
                self.assertEqual([x['billed_principal'] for x in r['rows']],[200,100])
                self.assertFalse(r['physical_witness'][0]['ok'])
                self.assertEqual(r['physical_witness'][0]['missing'],1)
                self.assertTrue(r['errors'])
                if CORE.is_file():
                    r.update(schema=1,source_page_count=1)
                    with TemporaryDirectory() as td:
                        rc,summary,out=run_core(CORE,r,Path(td),'normal')
                        self.assertEqual(rc,2);self.assertFalse(out.exists())
    def test_dated_merchant_with_summary_suffix_remains_transaction(self):
        d=synthetic_sh()
        for t in d['pages'][0]['tokens']:
            if t['text']=='가상연구용문구':t['text']='가상상호합계'
        r=parse(d)
        self.assertEqual(len(r['rows']),2)
        self.assertEqual(r['rows'][0]['merchant'],'가상상호합계')
        self.assertTrue(r['physical_witness'][0]['ok'])
        self.assertFalse(r['errors'])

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
