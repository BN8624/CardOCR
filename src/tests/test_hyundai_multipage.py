"""Synthetic raster/PDF roundtrip; injected OCR, actual independent pixel witness and Rust XLSX."""
import copy,hashlib,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image,ImageDraw,ImageFont
import pypdfium2 as pdfium
from test_hyundai_parser import page,row,summary,tok,cell
from hyundai_legacy_physical import witness
from dispatch import parse_document
from hyundai_parser import parse
import drop_app
from test_audit7_core_entry import CORE,run_core
from test_audit6_core_entry import cells

BANDS=[(65,120),(140,195),(215,360),(380,450),(470,500),(520,545),(565,590),(610,680),(700,760),(780,825),(845,900)]

def make_page(n):
    p=page(n,sm=False);p["tokens"]=[x for x in p["tokens"] if n==1]
    if n==1:
        p["tokens"][1]["text"]="3,000"
    p["tokens"].append(tok(f"[{n}/3]PAGE",500,1360))
    tx=row(1,f"2031-03-{n:02}","VirtualShop"+str(n),1000,0,1000)
    tx["y"]=340
    p["_grid_rows"]=[tx]
    if n==3:
        g=summary(1,"\ucd1d\ud569\uacc4",3,3000,0);g["y"]=400
        p["_grid_rows"].append(g)
        p["tokens"].append(tok("\ucd1d\ud569\uacc4 3 \uac74",320,400))
    return p

def rendered_doc(folder,clipped=False):
    imgs=[];doc={"schema":1,"pages":[make_page(n) for n in (1,2,3)]}
    for n in (1,2,3):
        im=Image.new("RGB",(1000,1400),"white");d=ImageDraw.Draw(im)
        for y in (312,369):
            for l,r in BANDS:d.line((l,y,r,y),fill=(100,100,100),width=3)
        # Four independent lane ink bands, visible in original raster.
        def mark(j,y):
            for x in range(BANDS[j][0]+4,min(BANDS[j][0]+32,BANDS[j][1]-4),6):
                d.rectangle((x,y,x+3,y+13),fill="black")
        for j,v in ((0,f"03/{n:02}"),(1,"CARD"),(2,"VirtualShop"),(3,"1000"),(8,"1000")):
            mark(j,328)
        if clipped and n==2:
            for j,v in ((0,"03/05"),(2,"ClippedShop"),(3,"1000"),(8,"1000")):
                mark(j,390)
        d.text((500,1350),str(n),fill="black",font=ImageFont.load_default())
        imgs.append(im)
    f=folder/"synthetic.pdf";imgs[0].save(f,save_all=True,append_images=imgs[1:],resolution=72,quality=100,subsampling=0)
    with pdfium.PdfDocument(f) as pdf:
        for i,p in enumerate(doc["pages"]):
            pg=pdf[i];b=pg.render(scale=1)
            try:
                dest=folder/f"p{i+1}.png";b.to_pil().save(dest);p["image_path"]=str(dest)
            finally:b.close();pg.close()
    return doc

class Multi(unittest.TestCase):
    def test_raster_and_core(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);doc=rendered_doc(d)
            for p,role in zip(doc["pages"],["start","middle","end"]):
                self.assertEqual(len(witness(p,role) or []),1,role)
            result=parse_document(doc,"HYUNDAI")
            self.assertFalse(result["errors"],result["errors"])
            self.assertEqual([x["page"] for x in result["physical_pages"]],[1,2,3])
            rc,s,out=run_core(CORE,result,d,"good")
            self.assertEqual(rc,0,s);self.assertTrue(out.is_file())
            x=cells(out)
            self.assertEqual([x[f"L{i}"][0] for i in (2,3,4)],["1000"]*3)
            for kind in ("missing","duplicated","page_order","duplicate_pixels","clipped","counter"):
                broken=copy.deepcopy(doc)
                if kind=="missing":broken["pages"][1]["_grid_rows"].clear()
                elif kind=="duplicated":broken["pages"][1]["_grid_rows"]*=2
                elif kind=="page_order":broken["pages"][1],broken["pages"][2]=broken["pages"][2],broken["pages"][1]
                elif kind=="duplicate_pixels":broken["pages"][1]["image_path"]=broken["pages"][0]["image_path"]
                elif kind=="clipped":broken=rendered_doc(d,True)
                else:broken["pages"][1]["tokens"][-1]["text"]="[3/3]PAGE"
                try:r=parse_document(broken,"HYUNDAI")
                except ValueError:continue
                rc,s,out=run_core(CORE,r,d,kind)
                self.assertEqual(rc,2,(kind,s));self.assertFalse(out.exists())

    def test_mixed_and_historical_attestation(self):
        p=page(); ctx=[dict(start_page=1,statement_month="2031-04",transaction_year=2031,attestation=True)]
        p["_grid_rows"][0]["cells"][4]=cell(5);p["_grid_rows"][0]["cells"][5]=cell(2)
        r=parse({"pages":[p],"verified_segments":ctx})
        self.assertIsNone(r["rows"][0]["date"]);self.assertIn("date",r["rows"][0]["field_issues"])
        p=page();p["_grid_rows"][0]["cells"][0]=cell("2030.03.11")
        r=parse({"pages":[p],"verified_segments":ctx})
        self.assertEqual(r["rows"][0]["date"],"2030-03-11");self.assertIsNone(r["rows"][1]["date"])
        self.assertIn("date",r["rows"][1]["field_issues"])
        p=page();p["_grid_rows"][0]["cells"][0]={"primary":["2031.03.11"],"secondary":[("03.11",.99)]}
        r=parse({"pages":[p],"verified_segments":ctx})
        self.assertIsNone(r["rows"][0]["date"])
        self.assertIn("date",r["rows"][0]["field_issues"])
        p=page();p["_grid_rows"][0]["cells"][4]=cell(5);p["_grid_rows"][0]["cells"][5]=cell(1)
        r=parse({"pages":[p],"verified_segments":ctx})
        self.assertEqual(r["rows"][0]["date"],"2031-03-11")
        p=page();p["_grid_rows"][0]["cells"][0]=cell("12.31");p["_grid_rows"][1]["cells"][0]=cell("01.01")
        ctx[0]["statement_month"]="2032-01";ctx[0]["transaction_year"]=2031
        p=copy.deepcopy(p)
        p["tokens"]=[t for t in p["tokens"] if "2031-04" not in t["text"]]
        r=parse({"pages":[p],"verified_segments":ctx})
        self.assertIsNone(r["rows"][0]["date"]);self.assertIsNone(r["rows"][1]["date"])

    def test_gui_bound_context(self):
        if sys.platform!="win32":self.skipTest("local Windows path")
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);f=d/"local.pdf";f.write_bytes(b"%PDF-1.4\n%%EOF")
            ctx=[dict(start_page=1,statement_month="2031-04",transaction_year=2031,attestation=True)]
            h=hashlib.sha256(f.read_bytes()).hexdigest()
            args=drop_app.conversion_args(f,d/"out.xlsx",period_attestation=(h,ctx))
            self.assertIn("--local-pdf",args);self.assertIn(h,args)
            # The optional dialog is one-shot and no attestation is created
            # by a canceled confirmation.
            root=drop_app.tk.Tk()
            root.withdraw()
            ui=drop_app.DropApp(root)
            try:
                with patch.object(drop_app.simpledialog,"askstring",return_value="1,2031-04,2031"),patch.object(drop_app.messagebox,"askyesno",return_value=False):
                    ui.attest_next.set(True);self.assertFalse(ui.submit((str(f),)))
                    self.assertFalse(ui.attest_next.get());self.assertFalse(ui.running)
                with patch.object(drop_app.simpledialog,"askstring",return_value="1,2031-04,2031"),patch.object(drop_app.messagebox,"askyesno",return_value=True):
                    self.assertEqual(ui.confirm_period(f),(h,ctx))
            finally:ui.close()
            f.write_bytes(b"%PDF-1.4\nchanged\n%%EOF")
            with patch.object(drop_app,"run_cli") as call:
                with self.assertRaises(ValueError):
                    drop_app.convert_selected(f,period_attestation=(h,ctx))
                call.assert_not_called()

if __name__=="__main__":unittest.main()
