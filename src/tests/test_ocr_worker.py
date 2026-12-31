"""Synthetic inputs only. Run: python -m unittest discover -s src/tests -p test_ocr_worker.py."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
SRC=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(SRC))
from model_setup import checked_paths, MODEL_DIR, MODELS


def invoke(src,out,*args,env=None):
    return subprocess.run([sys.executable,str(SRC/"ocr_worker.py"),str(src),str(out),"--dpi","150",*map(str,args)],env=env,capture_output=True,timeout=150)


class TestOfflineReader(unittest.TestCase):
    def require_models(self):
        # Absence is an explicit skip; partial/corrupt models remain failures.
        if not any((MODEL_DIR / name).exists() for name in MODELS):
            self.skipTest('pinned OCR model files absent; tests never download models')
        return checked_paths()

    def test_model_integrity(self):
        self.assertEqual(len(self.require_models()),2)

    def test_missing_models_no_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); src=root/"demo.pdf"; out=root/"out.json"
            Image.new("RGB",(320,150),"white").save(src,"PDF",resolution=150)
            changed=dict(os.environ,CARD_OCR_MODELS=str(root/"absent"))
            result=invoke(src,out,env=changed)
            self.assertNotEqual(result.returncode,0)
            self.assertFalse(out.exists())
            self.assertNotIn(str(root).encode(),result.stderr)

    def test_scan_blank_second_page_does_not_commit(self):
        self.require_models()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); src=root/"demo.pdf"; out=root/"out.json"
            page=Image.new("RGB",(920,260),"white");d=ImageDraw.Draw(page)
            d.text((50,55),"SAMPLE 12345",fill="black",font=ImageFont.load_default(size=55))
            page.save(src,"PDF",resolution=150)
            ok=invoke(src,out)
            self.assertEqual(ok.returncode,0,ok.stderr)
            value=json.loads(out.read_text(encoding="utf8"))
            self.assertEqual((value["schema"],len(value["pages"])),(1,1))
            pg=value["pages"][0]
            self.assertIn("12345","".join(t["text"] for t in pg["tokens"]))
            self.assertTrue(all(0<=t["box"][0]<t["box"][2]<=pg['width'] and 0<=t["box"][1]<t["box"][3]<=pg['height'] for t in pg['tokens']))
            original=out.read_bytes()
            page.save(src,"PDF",resolution=150,save_all=True,append_images=[Image.new("RGB",page.size,"white")])
            bad=invoke(src,out)
            self.assertNotEqual(bad.returncode,0)
            self.assertEqual(original,out.read_bytes())


if __name__=="__main__":unittest.main()

