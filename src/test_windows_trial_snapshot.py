"""Synthetic immutable byte test; no Windows OS or real documents required."""
import hashlib,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import offline_windows as w
class TrialBytes(unittest.TestCase):
 def test_path_swap_cannot_change_validated_bytes(self):
  import pypdfium2 as pdf
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'synthetic_ok.pdf'
   d=pdf.PdfDocument.new();d.new_page(width=123,height=456);d.save(str(p));d.close()
   known=p.read_bytes()
   other=pdf.PdfDocument.new();other.new_page(width=100,height=200);other.save(str(Path(td)/'other.pdf'));other.close()
   with patch.object(w,'assert_disconnected'),patch.object(w,'_trial_path',return_value=p),patch.dict(w._TRIAL_HASHES,{p.name:hashlib.sha256(known).hexdigest()},clear=True):
    data=w.read_trial_pdf(p);p.write_bytes((Path(td)/'other.pdf').read_bytes())
    self.assertIs(w.verify_trial_bytes(p,data),data)
    with pdf.PdfDocument(data) as doc:
     page=doc[0];self.assertEqual(page.get_size(),(123.0,456.0));page.close()
    with self.assertRaises(RuntimeError):w.read_trial_pdf(p)
 def test_tampered_bytes_are_rejected(self):
  with patch.object(w,'assert_disconnected'),patch.object(w,'_trial_path',return_value=Path('synthetic_ok.pdf')),patch.dict(w._TRIAL_HASHES,{'synthetic_ok.pdf':hashlib.sha256(b'synthetic').hexdigest()},clear=True):
   with self.assertRaises(RuntimeError):w.verify_trial_bytes('synthetic_ok.pdf',b'other')
   with self.assertRaises(RuntimeError):w.verify_trial_bytes('synthetic_ok.pdf',bytearray(b'synthetic'))
 def test_disconnected_preflight_still_required(self):
  with patch.object(w,'assert_disconnected',side_effect=RuntimeError('synthetic network failure')):
   with self.assertRaisesRegex(RuntimeError,'network failure'):w.verify_trial_bytes('synthetic_ok.pdf',b'synthetic')
if __name__=='__main__':unittest.main()
