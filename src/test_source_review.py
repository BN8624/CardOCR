"""Synthetic tests. No PDFium/OCR or network preflight is bypassed for actual rendering."""
import hashlib, json, tempfile, unittest, sys
from pathlib import Path
from unittest.mock import patch
from source_review import SourceSession,items_from_summary,read_bound_pdf,SourceLinkError,open_window
HERE=Path(__file__).resolve().parent
PDF=(HERE/"synthetic"/"synthetic_ok.pdf").resolve()

def summary(page=1):
    return {"review_saved":True,"source_pdf_sha256":hashlib.sha256(PDF.read_bytes()).hexdigest(),
      "source_pages":1,"review_source_items":[{"item_id":"t:0:merchant","excel_location":"검토필요_거래내역!D2","field":"가맹점명",
        "reason":"가상 판독 불확실","page":page,"raw_merchant":"가상 OCR 후보","issuer":"NH"},
        {"item_id":"g:0","excel_location":"","field":"문서 검토","reason":"범위 미확정","page":None}]}

def synthetic_mock_loader(p):
    # Testing only: explicitly permits only this bundled synthetic fixture.
    assert p.resolve()==PDF
    return p.read_bytes()

class SourceReview(unittest.TestCase):
    def test_id_and_snapshot(self):
        captured=[]
        s=SourceSession(PDF,summary(),loader=synthetic_mock_loader,renderer=lambda data,page,count:captured.append((data,page,count)) or "view")
        self.assertEqual(s.open_item("t:0:merchant"),"view")
        self.assertEqual(captured,[(PDF.read_bytes(),1,1)])
        self.assertEqual(s.items[0].raw_merchant,"가상 OCR 후보")
        with self.assertRaises(SourceLinkError):s.open_item("g:0")
        with self.assertRaises(SourceLinkError):s.open_item("D2")
        self.assertEqual(len(captured),1)
    def test_invalid_pages(self):
        for p in (0,-1,2,True,"1",None):
            s=SourceSession(PDF,summary(p),loader=synthetic_mock_loader,renderer=lambda *_:self.fail("renderer called"))
            with self.assertRaises(SourceLinkError):s.open_item("t:0:merchant")
    def test_missing_duplicate_bad_schema(self):
        for d in ({"source_pages":0},{"source_pages":1,"review_source_items":None},
                   {"source_pages":1,"review_source_items":[{"item_id":"a"},{"item_id":"a"}]}):
            with self.assertRaises(SourceLinkError):items_from_summary(d)
    def test_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"fake.pdf"
            p.write_bytes(PDF.read_bytes())
            d=summary()
            s=SourceSession(p,d,loader=lambda p:p.read_bytes(),renderer=lambda *_:self.fail("renderer called"))
            p.write_bytes(b"changed")
            with self.assertRaises(SourceLinkError):s.open_item("t:0:merchant")
        d=summary();d.pop("source_pdf_sha256")
        with self.assertRaises(SourceLinkError):SourceSession(PDF,d,loader=lambda *_:self.fail("loader called"),renderer=lambda *_:self.fail("renderer called"))
    def test_bad_path_and_loader_failure(self):
        d=summary()
        with self.assertRaises(SourceLinkError):read_bound_pdf("https://example.invalid/f.pdf",d["source_pdf_sha256"],lambda *_:self.fail("loader called"))
        s=SourceSession(PDF,d,loader=lambda p:(_ for _ in ()).throw(RuntimeError("network guard")),renderer=lambda *_:self.fail("renderer called"))
        with self.assertRaises(RuntimeError):s.open_item("t:0:merchant")
    def test_mock_gui_selection(self):
        import tkinter as tk
        from tkinter import ttk
        from PIL import Image
        root=tk.Tk();root.withdraw()
        seen=[]
        try:
            s=SourceSession(PDF,summary(),loader=synthetic_mock_loader,renderer=lambda data,page,count:seen.append(page) or Image.new("RGB",(100,100),"white"))
            w=open_window(root,s);w.withdraw();root.update()
            tree=next(x for f in w.winfo_children() for x in f.winfo_children() if isinstance(x,ttk.Treeview))
            tree.selection_set("t:0:merchant");root.update()
            self.assertEqual(seen,[1])
            tree.selection_set("g:0");root.update()
            self.assertEqual(seen,[1])
            w.destroy()
        finally:root.destroy()

if __name__=="__main__":unittest.main()
