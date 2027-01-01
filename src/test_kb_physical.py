"""Synthetic PDF raster -> KB physical evidence -> real Rust XLSX.
OCR tokens and crop OCR values are injected; actual OCR model is not exercised.
"""
import copy,json,os,subprocess,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
from PIL import Image,ImageDraw
import pypdfium2 as pdfium
from test_shinhan_kb import synthetic_kb,token,row
from card_table import Table
from dispatch import parse_document
CORE=Path(os.environ.get("CARD_OCR_TEST_CORE",Path(__file__).parent/"core"/"target"/"debug"/("cardocr-core.exe" if os.name=="nt" else "cardocr-core")))
def fixture(adjust=False):
 d=synthetic_kb();ts=d["pages"][0]["tokens"]
 if adjust:
    ts.extend([token("처리결과",.91,.31),token("이용일",.20,.31),token("미포함",.15,.29)])
    ts.extend(row([(.09,"비자1234"),(.21,"320501"),(.32,"가상조정"),(.52,"-100"),(.63,"취소"),(.72,"320505"),(.81,"-100"),(.91,"처리")],.36))
    ts.extend(row([(.16,"합계1건"),(.52,"-100"),(.81,"-100")],.42))
 return d
class Tests(unittest.TestCase):
 def parse(self,d,extra=(),omit=()):
    # Render synthetic glyph-like ink blocks into a PDF then rasterize.
    # Pixel rows are independent of the candidate count, and may have
    # intentional no-OCR ink or missing ink to challenge the inventory.
    with tempfile.TemporaryDirectory() as td:
        p=Path(td);im=Image.new("RGB",(1000,1000),"white");draw=ImageDraw.Draw(im)
        pg=d["pages"][0]
        for t in pg["tokens"]:
            a,b,c,e=t["box"];cx=(a+c)//2;cy=(b+e)//2
            if cy<140 or cy>870 or (cx,cy) in omit:continue
            draw.rectangle((cx-4,cy-3,cx+4,cy+3),fill="black")
        for x,y in extra:draw.rectangle((x-4,y-3,x+4,y+3),fill="black")
        pdf=p/"synthetic.pdf";im.save(pdf,"PDF",resolution=72)
        with pdfium.PdfDocument(pdf) as doc:
            page=doc[0];bitmap=page.render(scale=1)
            try:bitmap.to_pil().save(p/"render.png")
            finally:bitmap.close();page.close()
        for pg in d["pages"]:pg.update(image_path=str(p/"render.png"),source="ocr")
        orig=Table.cells
        def injected(table,ys,cols,dy):
            # Preserve native Table source ownership and pixel inventory;
            # inject only second pass results rather than running models.
            from card_table import source_val
            return [{k:[v,q,v,.99] if v else ["",0,"",-1.] for k,(lo,hi) in cols.items() for v,q in [source_val(table.ts,y,lo,hi,dy)]} for y in ys]
        with patch.object(Table,"cells",injected):
            return parse_document(d,"KB")
 def core(self,result,ok):
    self.assertTrue(CORE.is_file())
    with tempfile.TemporaryDirectory() as td:
        p=Path(td);src=p/"p.json";dest=p/"out.xlsx"
        src.write_text(json.dumps(result,ensure_ascii=False),encoding="utf8")
        q=subprocess.run([str(CORE),str(src),str(dest),"--review"],capture_output=True,encoding="utf8")
        summary=json.loads(q.stdout)
        self.assertEqual(q.returncode,0 if ok else 2,summary["errors"])
        if ok:
            with zipfile.ZipFile(dest) as z:
                import xml.etree.ElementTree as ET
                ns={"m":"http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
                s=ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
                self.assertEqual(s.find(".//m:c[@r='F2']/m:v",ns).text,"400")
                self.assertEqual(s.find(".//m:c[@r='N2']/m:v",ns).text,"300")
                self.assertIsNone(s.find(".//m:c[@r='L2']/m:v",ns))
                self.assertIsNone(s.find(".//m:c[@r='M2']/m:v",ns))
 def test_normal_and_separate_adjustment(self):
    for adj in (False,True):
        r=self.parse(fixture(adj))
        self.assertFalse(r["errors"],r["errors"])
        self.assertEqual(len(r["physical_pages"][0]["row_ids"]),2)
        self.assertEqual(len(r["physical_pages"][0]["adjustment_row_ids"]),int(adj))
        self.core(r,True)
 def test_orphan_date_amount_lanes_and_footer(self):
    for extra in [[(620,210)],[(260,210),(620,210),(850,210)],[(149,210)],[(620,253),(850,253)],[(149,253)],[(620,232),(850,232)],[(620,132),(850,132)],[(620,235),(850,235)],[(620,236),(850,236)],[(620,244),(850,244)]]:
        r=self.parse(fixture(),extra=extra);self.assertTrue(r["errors"]);self.core(r,False)
    d=fixture();d["pages"][0]["tokens"].append(token("[1/2]PAGE",.7,.96))
    self.core(self.parse(d),False)
 def test_missing_pixel_lane_despite_ocr_token(self):
    for missing in ([(149,170)],[(260,170)],[(620,170)],[(850,170)]):
        r=self.parse(fixture(),omit=missing)
        self.assertFalse(r["physical_pages"],r["errors"])
        self.core(r,False)
    r=self.parse(fixture(True),omit=[(720,360)])
    self.assertFalse(r["physical_pages"],r["errors"])
    self.core(r,False)
 def test_duplicate_missing_and_reorder(self):
    for kind in ("duplicate","missing","order"):
        r=self.parse(fixture())
        if kind=="duplicate":r["rows"].append(copy.deepcopy(r["rows"][0]))
        elif kind=="missing":r["rows"].pop()
        else:r["rows"].reverse()
        self.core(r,False)
 def test_duplicate_source_pixels(self):
    d=fixture();d["pages"][0]["tokens"][-1]["text"]="[1/2]PAGE"
    second=copy.deepcopy(d["pages"][0]);second["page"]=2
    second["tokens"][-1]["text"]="[2/2]PAGE"
    d["pages"].append(second)
    r=self.parse(d)
    self.assertTrue(any("원문 이미지 중복" in e for e in r["errors"]),r["errors"])
    self.core(r,False)
 def test_adjustment_orphan_and_duplicate(self):
    r=self.parse(fixture(True),extra=[(810,385)])
    self.core(r,False)
    r=self.parse(fixture(True));r["adjustments"].append(copy.deepcopy(r["adjustments"][0]))
    self.core(r,False)
 def test_middle_subtotal_and_sign(self):
    d=fixture();d["pages"][0]["tokens"].append(token("소계",.13,.18))
    self.core(self.parse(d),False)
    d=fixture()
    for t in d["pages"][0]["tokens"]:
      if t["text"]=="300":t["text"]="-300"
      elif t["text"]=="700":t["text"]="100"
    self.core(self.parse(d),False)
if __name__=="__main__":unittest.main()
