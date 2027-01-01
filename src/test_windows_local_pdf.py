"""Synthetic source and mode boundaries; never opens a user statement."""
import hashlib,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import convert
import ocr_worker as worker
from local_windows_pdf import local_path,read_local_pdf

class LocalSelection(unittest.TestCase):
    def test_explicit_mode_restored_and_trial_default(self):
        with patch.object(convert,'_convert',side_effect=RuntimeError('synthetic')) as runner:
            if sys.platform=="win32":
                with self.assertRaisesRegex(RuntimeError,'synthetic'):
                    convert.convert('a','b',local_pdf=True)
                self.assertFalse(worker._windows_local_mode.get())
                self.assertTrue(runner.call_args.args[-1])
            else:
                with self.assertRaises(ValueError):convert.convert('a','b',local_pdf=True)
                runner.assert_not_called()
            with self.assertRaisesRegex(RuntimeError,'synthetic'):convert.convert('a','b')
            self.assertFalse(runner.call_args.args[-1])

    def test_selected_local_immutable_bytes(self):
        if sys.platform!="win32":
            with self.assertRaises(ValueError):local_path('a.pdf',kind='file')
            return
        with tempfile.TemporaryDirectory() as td:
            root=Path(td).resolve();p=root/"새 파일.pdf"
            p.write_bytes(b'%PDF-synthetic-A')
            data=read_local_pdf(p);p.write_bytes(b'%PDF-synthetic-B')
            self.assertEqual(data,b'%PDF-synthetic-A')
            self.assertNotEqual(hashlib.sha256(data).digest(),hashlib.sha256(p.read_bytes()).digest())
            for value in (Path('relative.pdf'),root/'absent.pdf',root/'x.pdf:stream'):
                with self.assertRaises((ValueError,OSError)):read_local_pdf(value)
            out=root/'prior.xlsx';out.write_bytes(b'prior')
            with self.assertRaises(ValueError):local_path(out,kind='output')
            self.assertEqual(out.read_bytes(),b'prior')

    def test_cli_staging_withholds_changed_source_and_preserves_prior(self):
        if sys.platform!="win32":return
        with tempfile.TemporaryDirectory() as td:
            root=Path(td).resolve();source=root/"in.pdf"
            source.write_bytes(b"%PDF-synthetic")
            original=convert.fingerprint(source)
            staged=root/"staged.xlsx";staged.write_bytes(b"synthetic staged")
            out=root/"out.xlsx"
            summary={"output":str(staged),"review_saved":False}
            source.write_bytes(b"changed")
            with self.assertRaises(RuntimeError):
                convert.publish_local_core_result(source,original,out,staged,0,summary)
            self.assertFalse(out.exists())
            source.write_bytes(b"%PDF-synthetic")
            out.write_bytes(b"prior")
            with self.assertRaises(RuntimeError):
                convert.publish_local_core_result(source,original,out,staged,0,summary)
            self.assertEqual(out.read_bytes(),b"prior")
            self.assertEqual(staged.read_bytes(),b"synthetic staged")

    def test_cli_rejects_inconsistent_normal_or_review_summary(self):
        if sys.platform!="win32":return
        from output_validation import NORMAL_STATUSES,expected_review
        import zipfile
        with tempfile.TemporaryDirectory() as td:
            root=Path(td).resolve();source=root/"in.pdf"
            source.write_bytes(b"%PDF-synthetic")
            original=convert.fingerprint(source);staged=root/"stage.xlsx";out=root/"out.xlsx"
            for code in (0,2):
                produced=staged if code==0 else expected_review(staged)
                with zipfile.ZipFile(produced,"w") as z:
                    z.writestr("[Content_Types].xml","");z.writestr("xl/workbook.xml","")
                bad={"output":str(produced),"review_saved":code==2,"rows":1,
                     "status":next(iter(NORMAL_STATUSES)),"errors":["synthetic review"],
                     "review_totals_partial":code==2}
                with self.assertRaises(ValueError):
                    convert.publish_local_core_result(source,original,out,staged,code,bad)
                self.assertFalse(out.exists());self.assertFalse(expected_review(out).exists())
                produced.unlink()

    def test_local_worker_does_not_disable_network_audit(self):
        # Explicitly install local mode in a disposable Python process; the
        # synthetic audit events never attempt an actual external connection.
        script=r"""
import sys
from unittest.mock import patch
import ocr_worker as w
with patch.object(sys,'platform','win32'),patch('offline_windows.assert_disconnected',side_effect=RuntimeError('strict trial')):
    try:w.isolate_worker()
    except RuntimeError as e:assert str(e)=='strict trial'
    else:raise AssertionError('default trial must retain preflight')
    t=w._windows_local_mode.set(True)
    try:
        w.isolate_worker()
        for event in ('socket.connect','socket.getaddrinfo','socket.sendto'):
            try:sys.audit(event,None,None)
            except PermissionError:pass
            else:raise AssertionError(event)
    finally:w._windows_local_mode.reset(t)
"""
        r=subprocess.run([sys.executable,'-B','-c',script],capture_output=True,timeout=20)
        self.assertEqual(r.returncode,0,r.stderr.decode(errors='replace'))

if __name__=='__main__':unittest.main()
