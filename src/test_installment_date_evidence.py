"""Independent synthetic parser/real Rust workbook tests. OCR grid is injected."""
import copy,json,os,subprocess,tempfile,unittest,zipfile
from pathlib import Path
from test_samsung_parser import demo,parse
from dispatch import parse_document
from output_validation import validated_output

CORE=Path(os.environ.get("CARD_OCR_TEST_CORE",Path(__file__).parent/"core"/"target"/"debug"/("cardocr-core.exe" if os.name=="nt" else "cardocr-core")))
def expected():
    d=demo();d["schema"]=1; pg=d["pages"][0]
    pg["tokens"]=[dict(text="삼성카드",box=[0,0,10,10])]
    rows=pg["samsung_grid"]["rows"]
    r=rows[4];r["date"]["text"]="12-01"
    for k in ("date","installment"):r[k]["alt"]={"text":r[k]["text"],"score":.99}
    for idx in (3,5,6):
        for k in ("principal","fee"):
            c=rows[idx].get(k)
            if c and c.get("text"):c["alt"]={"text":c["text"],"score":.99}
    return d
class Tests(unittest.TestCase):
    def test_original_failure_reproduction(self):
        d=demo();self.assertEqual(len(parse(d)["errors"]),0)
        r=d["pages"][0]["samsung_grid"]["rows"];r[4]["date"]["text"]="12-01"
        self.assertEqual(len(parse(d)["errors"]),14)
        r[0]["benefit_amount"]["text"]="-1000";del r[1]
        d["pages"][0]["samsung_grid"]["physical_row_witness"].pop(1)
        self.assertEqual(len(parse(d)["errors"]),1)
    def run_core(self,d,ok,excel_row=5,md="12-01"):
        self.assertTrue(CORE.is_file())
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);src=p/"p.json";dest=p/"x.xlsx"
            src.write_text(json.dumps(d,ensure_ascii=False),encoding="utf8")
            q=subprocess.run([str(CORE),str(src),str(dest),"--review"],capture_output=True,encoding="utf8")
            a=json.loads(q.stdout)
            self.assertEqual(q.returncode,0 if ok else 2,a["errors"])
            produced,review=validated_output(q.returncode,a,dest)
            self.assertEqual(review,not ok)
            if ok:
                self.assertEqual(a["installment_year_unknown_rows"],1)
                self.assertIn("할부연도 미확인",a["status"])
                with zipfile.ZipFile(produced) as z:
                    import xml.etree.ElementTree as ET
                    ns={"m":"http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
                    sheet=ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
                    self.assertIsNone(sheet.find(f".//m:c[@r='C{excel_row}']/m:v",ns))
                    strings=ET.fromstring(z.read("xl/sharedStrings.xml"))
                    cell=sheet.find(f".//m:c[@r='I{excel_row}']/m:v",ns)
                    self.assertIsNotNone(cell)
                    text="".join(strings[int(cell.text)].itertext())
                    self.assertIn(f"원문 이용일 {md}, 연도 미확인",text)
    def test_core_and_roundtrip(self):
        self.run_core(parse_document(expected(),"SAMSUNG"),True)
    def test_nh_synthetic_pdf_pixel_inventory_and_injected_reread(self):
        from test_nh_optional_month_contract import NHOptionalMonth,replace
        from unittest.mock import patch
        from PIL import Image
        import pypdfium2 as pdfium
        import sys,types
        t=NHOptionalMonth();t.setUp()
        try:
            # Synthetic page raster is round-tripped through a PDF, then used
            # for actual physical inventory. OCR readings remain injected.
            pdf=t.folder/"synthetic.pdf"
            Image.open(t.image).convert("RGB").save(pdf,"PDF",resolution=72)
            with pdfium.PdfDocument(pdf) as doc:
                page=doc[0];bitmap=page.render(scale=1)
                try:bitmap.to_pil().save(t.image)
                finally:bitmap.close();page.close()
            d=t.sample();replace(d,1,"2032-02-01","02/01")
            def measure(pg,info,bounds,top,end,engine):
                return dict(readings=[{k:(c[k],.99) for k in ("merchant","day","original","principal","fee","install")} for _,_,c in info],printed_rows=len(info),centers=[y for y,_,_ in info])
            def parsed(d):
                with patch.dict(sys.modules,{"nh_refine":types.SimpleNamespace(measure=measure,reread_printed_total=lambda *args:[("85",.99),("9",.99)]),"ocr_worker":types.SimpleNamespace(make_engine=lambda _:None)}):
                    return parse_document(d,"NH")
            result=parsed(d)
            self.assertFalse(result["errors"],result["errors"])
            self.run_core(result,True,2,"02-01")
            bad=copy.deepcopy(d);replace(bad,1,"4/2","4/1")
            r=parsed(bad);self.assertIsNone(r["rows"][0]["date"]);self.run_core(r,False)
            # Identical MM/DD in the complete period resolves only first round.
            good=copy.deepcopy(bad);replace(good,1,"02/01","02/10")
            r=parsed(good);self.assertEqual(r["rows"][0]["date"],"2032-02-10")
        finally:t.tearDown()
    def test_invalid_source_evidence(self):
        for bad in ("02-30","1O-01","12-02"):
            d=expected();r=d["pages"][0]["samsung_grid"]["rows"][4];r["date"]["alt"]["text"]=bad
            self.run_core(parse_document(d,"SAMSUNG"),False)
        d=expected();d["pages"][0]["samsung_grid"]["rows"][4]["installment"]["alt"]["text"]="3/1"
        self.run_core(parse_document(d,"SAMSUNG"),False)
    def test_core_rejects_tampering(self):
        for kind in ("date","round","period","inventory","money","cancel","original_date","control"):
            d=parse_document(expected(),"SAMSUNG");r=d["rows"][-1]
            if kind=="date":r["installment_date_evidence"]["reread"]="12-02"
            elif kind=="round":r["installment_round"]=1
            elif kind=="period":r["period_start"]="2030-12-09"
            elif kind=="inventory":d["physical_pages"][0]["row_ids"].pop()
            elif kind=="money":r["billed_principal"]+=1
            elif kind=="cancel":r["cancel"]=True
            elif kind=="original_date":r["original_date"]="12-02"
            else:
                for c in d["checks"]:c["printed_control_verified"]=False
            self.run_core(d,False)

if __name__=="__main__":unittest.main()
