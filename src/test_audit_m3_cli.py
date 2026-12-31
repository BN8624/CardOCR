"""Audit M3: legacy draft with unresolved cell must be review-only, never a normal value."""
import json,os,subprocess,tempfile,unittest,zipfile,xml.etree.ElementTree as E
from pathlib import Path
class AuditM3(unittest.TestCase):
    def test_legacy_draft_is_review_only(self):
        core=Path(os.environ.get('CARD_OCR_TEST_CORE',''))
        self.assertTrue(core.is_file(),'CARD_OCR_TEST_CORE must be a built Rust binary')
        row={'page':1,'statement_scope':'synthetic','source':'p1r1','physical_row_id':'p1r1','statement_month':'2032-05','date':'2032-05-03','merchant':'TEST MERCHANT',
             'original_amount':1000,'billed_principal':1000,'fee':None,'billed_amount':None,'type':'synthetic','field_issues':{'fee':['synthetic unknown']}}
        fixture={'schema':1,'issuer':'NH','layout':'synthetic','source_page_count':1,'covered_pages':[1],
                 'physical_required_pages':[1],'physical_pages':[{'page':1,'row_ids':['p1r1']}],'rows':[row],
                 'checks':[{'name':'synthetic principal','expected':1000,'actual':1000,'ok':True,'metric':'billed_principal','page':1}]}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);inp=root/'input.json';out=root/'output.xlsx';inp.write_text(json.dumps(fixture),encoding='utf-8')
            p=subprocess.run([str(core.resolve()),str(inp),str(out),'--draft'],capture_output=True,encoding='utf-8',timeout=45)
            self.assertEqual(p.returncode,2,p.stderr);s=json.loads(p.stdout)
            self.assertTrue(s['review_saved']);self.assertFalse(out.exists())
            actual=Path(s['output']);self.assertTrue(actual.name.endswith('_\uac80\ud1a0\ud544\uc694.xlsx'))
            self.assertFalse((root/'output_\ubbf8\uac80\uc99d.xlsx').exists())
            with zipfile.ZipFile(actual) as z:
                self.assertIsNone(z.testzip())
                ns={'x':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'};node=E.fromstring(z.read('xl/worksheets/sheet1.xml'))
                cell=node.find('.//x:c[@r="M2"]',ns)
                self.assertIsNotNone(cell);self.assertIsNone(cell.find('x:v',ns))
if __name__=='__main__':unittest.main()
