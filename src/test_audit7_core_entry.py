"""Issue #7: public synthetic JSON through actual Rust CLI, never OCR."""
import json, os, subprocess, sys, tempfile, unittest, zipfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
CORE=Path(os.environ.get("CARD_OCR_TEST_CORE", str(HERE/"core"/"target"/"debug"/("cardocr-core.exe" if os.name=="nt" else "cardocr-core"))))
BASELINE=os.environ.get("CARD_OCR_PRE_AUDIT_CORE")
ISSUERS=("NH","SHINHAN","SAMSUNG","HYUNDAI","KB")

def fixture(issuer, proof=True, marker=True):
    row={"page":1,"statement_month":"2032-06","statement_month_basis":"printed_statement",
         "printed_statement_month":"2032-06","date":"2032-05-03","merchant":"VirtualShopA",
         "original_amount":1000,"billed_principal":1000,"fee":0,"billed_amount":1000,
         "type":"usage","source":"p1r1"}
    obj={"schema":1,"issuer":issuer,"layout":"synthetic","source_page_count":1,
         "covered_pages":[1],"rows":[row],"checks":[{"name":"p1 principal","expected":1000,
         "actual":1000,"ok":True,"metric":"billed_principal","page":1}]}
    if proof:
        row["physical_row_id"]="p1:row1"
        obj["physical_pages"]=[{"page":1,"row_ids":["p1:row1"]}]
    if marker:obj["physical_required_pages"]=[1]
    return obj

def run_core(core, obj, folder, stem, review=False):
    inp=folder/(stem+".json");out=folder/(stem+".xlsx")
    inp.write_text(json.dumps(obj,ensure_ascii=False),encoding="utf-8")
    cmd=[str(core),str(inp),str(out)]
    if review:cmd.append("--review")
    proc=subprocess.run(cmd,capture_output=True,text=True,encoding="utf-8",timeout=30)
    if proc.returncode not in (0,2):raise AssertionError(proc.stderr)
    summary=json.loads(proc.stdout)
    return proc.returncode,summary,out

class Audit7CLI(unittest.TestCase):
    def test_nh_coverless_detail_review_retains_proved_amounts_only(self):
        # Synthetic parser fixture and explicit synthetic physical witness.
        # The normal writer must reject the incomplete billing scope even
        # when each row is independently proved; the review workbook retains
        # correctly reconciled principal/fee/derived billed amounts.
        from test_nh_parser import NHTest
        from nh_parser import parse
        import xml.etree.ElementTree as ET
        z=parse(NHTest.coverless())
        self.assertTrue(z['errors'])
        z.update(schema=1,source_page_count=1,physical_required_pages=[1],
                 physical_pages=[{'page':1,'row_ids':['p1r1','p1r2']}])
        for i,r in enumerate(z['rows'],1):r['physical_row_id']='p1r'+str(i)
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td)
            rc,s,o=run_core(CORE,z,folder,'coverless_normal')
            self.assertEqual(rc,2);self.assertFalse(o.exists())
            self.assertFalse(s['output'])
            rc,s,o=run_core(CORE,z,folder,'coverless_review',review=True)
            self.assertEqual(rc,2);self.assertTrue(s['review_saved'])
            with zipfile.ZipFile(s['output']) as f:
                root=ET.fromstring(f.read('xl/worksheets/sheet1.xml'))
            ns={'x':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
            cells={c.attrib.get('r'):c.findtext('x:v',None,ns) for c in root.findall('.//x:c',ns)}
            self.assertEqual([cells.get(k) for k in ['L2','M2','N2','L3','M3','N3']],
                             ['90','9','99','-5','0','-5'])
    def test_missing_original_proof_blocks_every_issuer(self):
        self.assertTrue(CORE.is_file(), f"Build Rust CLI first: {CORE}")
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td)
            for issuer in ISSUERS:
                with self.subTest(issuer=issuer):
                    bad=fixture(issuer,proof=False,marker=False)
                    # Optional frozen, pre-fix executable proves the audited
                    # reproduction previously passed; CI tests current only.
                    if BASELINE:
                        rc,s,o=run_core(Path(BASELINE),bad,folder,issuer+"_old")
                        self.assertEqual(rc,0)
                        self.assertTrue(o.is_file())
                    rc,s,o=run_core(CORE,bad,folder,issuer+"_bad")
                    self.assertEqual(rc,2)
                    self.assertFalse(o.exists())
                    self.assertFalse(s.get("output"))
                    rc,s,o=run_core(CORE,bad,folder,issuer+"_review",review=True)
                    self.assertEqual(rc,2);self.assertFalse(o.exists())
                    self.assertTrue(s["review_saved"])
                    self.assertEqual(s["review_candidate_count"],0)
                    self.assertTrue(any(x["item_id"]=="t:0:source" for x in s["review_source_items"]))
                    with zipfile.ZipFile(s["output"]) as z:self.assertIsNone(z.testzip())
                    rc,s,o=run_core(CORE,fixture(issuer,proof=True,marker=False),folder,issuer+"_nomarker")
                    self.assertEqual(rc,2);self.assertFalse(o.exists())
                    rc,s,o=run_core(CORE,fixture(issuer),folder,issuer+"_good")
                    self.assertEqual(rc,0);self.assertTrue(o.is_file())

if __name__=="__main__":unittest.main()
