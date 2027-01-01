"""Synthetic raster/PDF roundtrip; injected OCR, actual independent pixel witness and Rust XLSX."""
import copy,hashlib,json,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch, Mock
from types import SimpleNamespace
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

    def test_billing_month_boundary_attestation(self):
        cases=[
            ("2032-02",["12.25","02.03"],False),
            ("2032-01",["11.25","01.03"],False),
            ("2032-01",["12.25","01.03"],False),
            ("2032-01",["12.25","12.28"],True),
        ]
        for billing, dates, allowed in cases:
            with self.subTest(billing=billing,dates=dates):
                p=page(sm=False)
                p["tokens"].append(tok("청구연월:"+billing,250,30))
                for i, b in enumerate(p["_grid_rows"][:-1]):
                    b["cells"][0]=cell(dates[i%2])
                ctx=[dict(start_page=1,statement_month=billing,transaction_year=2031,attestation=True)]
                result=parse({"pages":[p],"verified_segments":ctx})
                self.assertEqual(len(result["rows"]),5)
                if allowed:
                    self.assertFalse(result["errors"],result["errors"])
                    self.assertTrue(all(r["date"] is not None and r["date_source"]=="user" for r in result["rows"]))
                else:
                    self.assertTrue(result["errors"])
                    self.assertTrue(all(r["date"] is None and "date" in r["field_issues"] for r in result["rows"]))
                    self.assertTrue(all(r.get("date_source") is None for r in result["rows"]))

    def test_core_independent_billing_month_boundary(self):
        # Bypass the parser date veto deliberately: inject its previous
        # plausible-looking expanded dates into a verified physical inventory.
        # Rust must reject these on its own and hide the dates in review output.
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);base=parse_document(rendered_doc(d),"HYUNDAI")
            self.assertFalse(base["errors"],base["errors"])
            for index,(billing,dates,allowed) in enumerate([
                ("2032-02",["12-25","02-03"],False),
                ("2032-01",["11-25","01-03"],False),
                ("2032-01",["12-25","01-03"],False),
                ("2032-01",["12-25","12-28"],True),
            ]):
                obj=copy.deepcopy(base)
                obj["verified_segments"]=[dict(start_page=1,statement_month=billing,transaction_year=2031,attestation=True)]
                for i,r in enumerate(obj["rows"]):
                    date=dates[i%2]
                    r.update(date="2031-"+date,source_date=date,date_source="user",segment_start_page=1,
                             statement_month=billing,printed_statement_month=None,statement_month_basis="user_attested",period_source="user")
                rc,s,out=run_core(CORE,obj,d,"mixed_"+str(index),review=True)
                self.assertEqual(rc,0 if allowed else 2,s)
                self.assertEqual(out.is_file(),allowed)
                if not allowed:
                    self.assertTrue(s["review_saved"])
                    from test_audit6_core_entry import cells
                    x=cells(Path(s["output"]))
                    for i in (2,3,4):self.assertIsNone(x.get(f"C{i}",(None,))[0])
                    # Missing supplemental parser source_date must not bypass
                    # the core veto when expanded user dates still span sides.
                    forged=copy.deepcopy(obj)
                    # A false "printed" provenance cannot make the original
                    # yearless source dates pass the Rust mixed-segment veto.
                    for row in forged["rows"]:row["date_source"]="printed"
                    rc,s,out=run_core(CORE,forged,d,"forged_"+str(index),review=True)
                    self.assertEqual(rc,2);self.assertFalse(out.is_file())
                    for row in obj["rows"]:row.pop("source_date",None)
                    rc,s,out=run_core(CORE,obj,d,"no_source_"+str(index),review=True)
                    self.assertEqual(rc,2);self.assertFalse(out.is_file())
            # A source date without a year must count even when its expanded
            # user date was already withheld, including on another page.
            obj=copy.deepcopy(base);billing="2032-02"
            obj["verified_segments"]=[dict(start_page=1,statement_month=billing,transaction_year=2031,attestation=True)]
            for row in obj["rows"]:
                row.update(date="2031-12-25",source_date="12-25",date_source="user",segment_start_page=1,
                           statement_month=billing,printed_statement_month=None,statement_month_basis="user_attested",period_source="user")
            obj["rows"][-1].update(date=None,source_date="02-03",date_source=None)
            rc,s,out=run_core(CORE,obj,d,"missing_user_expansion",review=True)
            self.assertEqual(rc,2);self.assertFalse(out.is_file())
            x=cells(Path(s["output"]))
            for i in (2,3,4):self.assertIsNone(x.get(f"C{i}",(None,))[0])
            # A complete printed date is not an ambiguous partial date.
            obj["rows"][-1].update(date="2031-02-03",source_date="2031-02-03",date_source="printed")
            rc,s,out=run_core(CORE,obj,d,"printed_prioritized",review=True)
            self.assertEqual(rc,0,s);self.assertTrue(out.is_file())

    def test_latest_occurrence_attested_year(self):
        from hyundai_parser import latest_monthday_before_statement_end
        self.assertEqual(latest_monthday_before_statement_end("02-29","2033-02"),"2032-02-29")
        self.assertEqual(latest_monthday_before_statement_end("02-29","2036-01"),"2032-02-29")
        self.assertEqual(latest_monthday_before_statement_end("02-28","2033-02"),"2033-02-28")
        self.assertEqual(latest_monthday_before_statement_end("02-29","2100-02"),"2096-02-29")
        self.assertIsNone(latest_monthday_before_statement_end("02-29","1900-02"))
        self.assertIsNone(latest_monthday_before_statement_end("02-30","2032-02"))
        for billing, dates, year, allowed in [
            ("2032-02",["01.05","01.20"],2031,False),
            ("2032-02",["01.05","01.20"],2032,True),
            ("2032-01",["12.25","12.28"],2031,True),
            ("2033-02",["02.29","02.29"],2032,True),
            ("2033-02",["02.29","02.29"],2028,False),
            ("2033-02",["02.28","02.28"],2033,True),
            ("2033-02",["02.28","02.28"],2032,False),
        ]:
            with self.subTest(billing=billing,dates=dates,year=year):
                p=page(sm=False)
                p["tokens"].append(tok("청구연월:"+billing,250,30))
                for i,b in enumerate(p["_grid_rows"][:-1]):b["cells"][0]=cell(dates[i%2])
                ctx=[dict(start_page=1,statement_month=billing,transaction_year=year,attestation=True)]
                result=parse({"pages":[p],"verified_segments":ctx})
                if allowed:
                    self.assertFalse(result["errors"],result["errors"])
                    self.assertTrue(all(r["date"].startswith(str(year)) and r["date_source"]=="user" for r in result["rows"]))
                else:
                    self.assertTrue(result["errors"])
                    self.assertTrue(all(r["date"] is None and "date" in r["field_issues"] for r in result["rows"]))
                    self.assertTrue(all(r.get("date_source") is None for r in result["rows"]))
        # A missing terminal summary cannot leave the stale year on a row
        # before the segment's closed() validation is reached.
        p=page(sm=False);p["tokens"].append(tok("청구연월:2032-02",250,30));p["_grid_rows"].pop()
        for b in p["_grid_rows"]:b["cells"][0]=cell("01.05")
        result=parse({"pages":[p],"verified_segments":[dict(start_page=1,statement_month="2032-02",transaction_year=2031,attestation=True)]})
        self.assertTrue(result["errors"]);self.assertTrue(all(r["date"] is None for r in result["rows"]))
        # A complete printed historical date is never forced to the most recent year.
        p=page(sm=False);p["tokens"].append(tok("청구연월:2032-02",250,30))
        for b in p["_grid_rows"][:-1]:b["cells"][0]=cell("2030.01.05")
        result=parse({"pages":[p]})
        self.assertTrue(all(r["date"]=="2030-01-05" and r["date_source"]=="printed" for r in result["rows"]))

    def test_core_requires_partial_source_date_for_user_year(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);obj=parse_document(rendered_doc(d),"HYUNDAI")
            self.assertFalse(obj["errors"])
            obj["verified_segments"]=[dict(start_page=1,statement_month="2032-02",transaction_year=2032,attestation=True)]
            for row in obj["rows"]:
                row.update(date="2032-01-05",source_date="01-05",date_source="user",segment_start_page=1,
                           statement_month="2032-02",printed_statement_month=None,statement_month_basis="user_attested",period_source="user")
            rc,summary,out=run_core(CORE,obj,d,"valid_evidence",review=True)
            self.assertEqual(rc,0,summary);self.assertTrue(out.is_file())
            for i,replacement in enumerate((None,"","01-06","2032-01-05")):
                malformed=copy.deepcopy(obj)
                if replacement is None:malformed["rows"][0].pop("source_date")
                else:malformed["rows"][0]["source_date"]=replacement
                rc,summary,out=run_core(CORE,malformed,d,"invalid_evidence"+str(i),review=True)
                self.assertEqual(rc,2,summary);self.assertFalse(out.is_file())
                self.assertTrue(summary["review_saved"])
                x=cells(Path(summary["output"]))
                self.assertIsNone(x.get("C2",(None,))[0])
                self.assertIsNotNone(x.get("C3",(None,))[0])

    def test_core_independent_latest_occurrence(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);base=parse_document(rendered_doc(d),"HYUNDAI")
            self.assertFalse(base["errors"],base["errors"])
            for index,(billing,dates,year,allowed) in enumerate([
                ("2032-02",["01-05","01-20"],2031,False),
                ("2032-02",["01-05","01-20"],2032,True),
                ("2032-01",["12-25","12-28"],2031,True),
                ("2033-02",["02-29","02-29"],2032,True),
                ("2033-02",["02-29","02-29"],2028,False),
                ("2033-02",["02-28","02-28"],2033,True),
                ("2033-02",["02-28","02-28"],2032,False),
                ("2032-02",["01-05","01-20"],2033,False),
            ]):
                obj=copy.deepcopy(base)
                obj["verified_segments"]=[dict(start_page=1,statement_month=billing,transaction_year=year,attestation=True)]
                for i,r in enumerate(obj["rows"]):
                    date=dates[i%2]
                    r.update(date=str(year)+"-"+date,source_date=date,date_source="user",segment_start_page=1,
                             statement_month=billing,printed_statement_month=None,statement_month_basis="user_attested",period_source="user")
                rc,s,out=run_core(CORE,obj,d,"recent_"+str(index),review=True)
                self.assertEqual(rc,0 if allowed else 2,s);self.assertEqual(out.is_file(),allowed)
                if not allowed:
                    self.assertTrue(s["review_saved"])
                    x=cells(Path(s["output"]))
                    for i in (2,3,4):self.assertIsNone(x.get("C"+str(i),(None,))[0])
                    # Do not allow the stale year to become printed by changing its label.
                    for row in obj["rows"]:row["date_source"]="printed"
                    rc,s,out=run_core(CORE,obj,d,"stale_forged_"+str(index),review=True)
                    self.assertEqual(rc,2);self.assertFalse(out.is_file())
                elif index==1:
                    # Complete printed historical date is not subject to this rule, even
                    # in an otherwise user-attested segment. No auto-rewrite.
                    for row in obj["rows"]:row.update(date="2030-01-05",source_date="2030-01-05",date_source="printed")
                    rc,s,out=run_core(CORE,obj,d,"printed_historical",review=True)
                    self.assertEqual(rc,0,s);self.assertTrue(out.is_file())

    def test_compact_latest_occurrence_review_only(self):
        from test_hyundai_compact import sample
        from hyundai_compact import parse as compact_parse
        for year,allowed in [(2031,False),(2032,True)]:
            doc=sample()
            for token in doc["pages"][0]["tokens"]:
                if token["text"].startswith("2031."):
                    token["text"]="01.05 현대카드"
            doc["verified_segments"]=[dict(start_page=1,statement_month="2032-02",transaction_year=year,attestation=True)]
            r=compact_parse(doc)
            self.assertTrue(r["errors"])
            if allowed:self.assertTrue(all(row["date"]=="2032-01-05" and row["date_source"]=="user" for row in r["rows"]))
            else:self.assertTrue(all(row["date"] is None and row["date_source"] is None for row in r["rows"]))

    def test_gui_bound_context(self):
        # Drive the Windows-only selection contract everywhere, without
        # pretending the host OS has Windows path APIs or requiring a display.
        # Patch the module's sys reference, not global sys.platform.
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);f=d/"local.pdf";f.write_bytes(b"%PDF-1.4\n%%EOF")
            ctx=[dict(start_page=1,statement_month="2031-04",transaction_year=2031,attestation=True)]
            h=hashlib.sha256(f.read_bytes()).hexdigest()
            with patch.object(drop_app,"sys",SimpleNamespace(platform="win32",executable=sys.executable)), \
                 patch.object(drop_app,"source_pdf",return_value=f) as source, \
                 patch.object(drop_app,"output_folder",return_value=d):
                args=drop_app.conversion_args(f,d/"out.xlsx",period_attestation=(h,ctx))
                self.assertIn("--local-pdf",args)
                self.assertEqual(args[args.index("--verified-segments-source-sha256")+1],h)
                self.assertEqual(json.loads(args[args.index("--verified-segments-json")+1]),ctx)
                with self.assertRaises(ValueError):
                    drop_app.conversion_args(f,d/"out.xlsx",strict_trial=True,period_attestation=(h,ctx))
                ui=object.__new__(drop_app.DropApp)
                ui.root=Mock();ui.running=False;ui.choosing=False;ui.drop_pending=False;ui.strict_trial=False
                ui.attest_next=Mock();ui.attest_next.get.return_value=True
                ui.status=Mock()
                with patch.object(drop_app.simpledialog,"askstring",return_value="1,2031-04,2031"), \
                     patch.object(drop_app.messagebox,"askyesno",return_value=False), \
                     patch.object(drop_app.threading,"Thread") as thread:
                    self.assertFalse(ui.submit((str(f),)))
                    source.assert_called_with(str(f))
                    ui.attest_next.set.assert_called_once_with(False)
                    self.assertFalse(ui.running);self.assertFalse(ui.choosing)
                    thread.assert_not_called()
                with patch.object(drop_app.simpledialog,"askstring",return_value="1,2031-04,2031"), \
                     patch.object(drop_app.messagebox,"askyesno",return_value=True):
                    self.assertEqual(ui.confirm_period(f),(h,ctx))
                    other=d/"other.pdf";other.write_bytes(b"%PDF-1.4\nOther\n%%EOF")
                    self.assertNotEqual(ui.confirm_period(other)[0],h)
                f.write_bytes(b"%PDF-1.4\nchanged\n%%EOF")
                with patch.object(drop_app,"run_cli") as call:
                    with self.assertRaises(ValueError):
                        drop_app.convert_selected(f,period_attestation=(h,ctx))
                    call.assert_not_called()

    def test_gui_native_platform_contract(self):
        # Native Windows path APIs and Tk lifecycle are exercised on Windows.
        # On other hosts, run the actual rejection path rather than skip.
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);f=d/"local.pdf";f.write_bytes(b"%PDF-1.4\n%%EOF")
            ctx=[dict(start_page=1,statement_month="2031-04",transaction_year=2031,attestation=True)]
            h=hashlib.sha256(f.read_bytes()).hexdigest()
            if sys.platform!="win32":
                with self.assertRaises(ValueError):
                    drop_app.conversion_args(f,d/"out.xlsx",period_attestation=(h,ctx))
                with patch.object(drop_app,"run_cli") as call:
                    with self.assertRaises(ValueError):
                        drop_app.convert_selected(f,period_attestation=(h,ctx))
                    call.assert_not_called()
                return
            args=drop_app.conversion_args(f,d/"out.xlsx",period_attestation=(h,ctx))
            self.assertIn("--local-pdf",args);self.assertIn(h,args)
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
