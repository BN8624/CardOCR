import unittest,tempfile,sys
from unittest.mock import patch
from pathlib import Path
import ocr_worker as w
class FailClosed(unittest.TestCase):
 def test_model_initialization_is_typed_fatal(self):
  from pipeline_errors import OCRFatalError
  with patch.object(w,'_make_engine',side_effect=RuntimeError('synthetic_model_fail')):
   with self.assertRaises(OCRFatalError):w.make_engine(2)
 def test_cell_recognition_protocol_is_typed_fatal(self):
  from pipeline_errors import OCRFatalError
  from types import SimpleNamespace
  import numpy as np
  fake=SimpleNamespace(_load_rec_model=lambda:lambda _:SimpleNamespace(txts=[],scores=[]))
  with self.assertRaises(OCRFatalError):w.recognize_crops(fake,[np.full((8,8,3),255,dtype='uint8')])
 def test_guard_failure(self):
  with tempfile.TemporaryDirectory() as td:
   o=Path(td)/'o.json'
   with patch.object(w,'isolate_worker',side_effect=RuntimeError('synthetic_guard_fail')):
    with self.assertRaisesRegex(RuntimeError,'synthetic_guard_fail'):w.run(Path(td)/'missing.pdf',o,continue_unreadable_pages=True)
   self.assertFalse(o.exists())
 def test_model_failure(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'p.pdf';p.write_bytes(b'synthetic');o=Path(td)/'o.json'
   with patch.object(w,'make_engine',side_effect=RuntimeError('synthetic_model_fail')):
    with self.assertRaisesRegex(RuntimeError,'synthetic_model_fail'):w.run(p,o,continue_unreadable_pages=True)
   self.assertFalse(o.exists())
 def test_io_failure(self):
  with tempfile.TemporaryDirectory() as td:
   o=Path(td)/'o.json'
   with self.assertRaises(FileNotFoundError):w.run(Path(td)/'missing.pdf',o,continue_unreadable_pages=True)
   self.assertFalse(o.exists())
 def test_unsupported_size(self):
  import pypdfium2 as pdf
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'p.pdf';d=pdf.PdfDocument.new();d.new_page(width=3600,height=3600);d.save(str(p));d.close()
   o=Path(td)/'o.json'
   with patch.object(w,'make_engine',return_value=lambda _:None):
    with self.assertRaisesRegex(ValueError,'페이지 크기가 지원 범위를'):w.run(p,o,continue_unreadable_pages=True,threads=1)
   self.assertFalse(o.exists())
 def test_incoherent_engine_response_is_fatal(self):
  import pypdfium2 as pdf
  from types import SimpleNamespace
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'p.pdf';d=pdf.PdfDocument.new();d.new_page(width=72,height=72);d.save(str(p));d.close()
   o=Path(td)/'o.json'
   bad=SimpleNamespace(txts=['synthetic'],boxes=None,scores=[])
   with patch.object(w,'make_engine',return_value=lambda _:bad):
    with self.assertRaisesRegex(RuntimeError,'응답 형식 오류'):w.run(p,o,continue_unreadable_pages=True,threads=1)
   self.assertFalse(o.exists())
 def test_invalid_geometry_is_page_local(self):
  import pypdfium2 as pdf,numpy as np,json
  from types import SimpleNamespace
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'p.pdf';d=pdf.PdfDocument.new();d.new_page(width=72,height=72);d.new_page(width=72,height=72);d.save(str(p));d.close()
   o=Path(td)/'o.json'
   bad=SimpleNamespace(txts=['synthetic'],boxes=[np.array([[1,1],[1,1],[1,1],[1,1]])],scores=[.99])
   good=SimpleNamespace(txts=['synthetic'],boxes=[np.array([[1,1],[10,1],[10,10],[1,10]])],scores=[.99])
   results=iter([bad,good])
   with patch.object(w,'make_engine',return_value=lambda _:next(results)):w.run(p,o,continue_unreadable_pages=True,threads=1)
   r=json.loads(o.read_text())
   self.assertEqual([x['page'] for x in r['pages'] if x.get('page_error')],[1]);self.assertEqual(r['pages'][0]['tokens'],[]);self.assertEqual(r['pages'][1]['page'],2)
if __name__=='__main__':unittest.main()
