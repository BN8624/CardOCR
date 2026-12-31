import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import multiprocessing as mp
from merchant_dictionary import MerchantDictionary,DictionaryError,_lock

def hold_lock(path,ready,release):
    with _lock(Path(path)):
        ready.set();release.wait(10)

class DictionaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"dict.json"
        self.d=MerchantDictionary(self.path)
    def tearDown(self):self.tmp.cleanup()
    def test_no_file_on_lookup_and_cancel(self):
        self.assertFalse(self.d.suggest("가상 OCR").candidates)
        with self.assertRaises(DictionaryError):self.d.confirm("가상 OCR","가상 점포",confirmed=False)
        self.assertFalse(self.path.exists())
        self.assertFalse(self.path.with_suffix(".json.lock").exists())
    def test_persistence_and_provenance(self):
        e=self.d.confirm("가상 OCR","가상 점포","NH",confirmed=True)
        e2=MerchantDictionary(self.path).entries()[0]
        self.assertEqual(e,e2);self.assertEqual(e["source"],"user_confirmed")
        s=self.d.suggest("가상 OCR","NH")
        self.assertEqual(s.candidates[0].source,"dictionary_suggestion")
        self.assertFalse(s.auto_apply);self.assertEqual(s.candidates[0].entry_id,e["id"])
    def test_duplicate_idempotent(self):
        a=self.d.confirm("가상","가상점","NH",confirmed=True)
        b=self.d.confirm("가상","가상점","NH",confirmed=True)
        self.assertEqual(a["id"],b["id"]);self.assertEqual(len(self.d.entries()),1)
    def test_conflict_preserved(self):
        self.d.confirm("가상OCR","가상점 A","NH",confirmed=True)
        self.d.confirm("가상OCR","가상점 B","NH",confirmed=True)
        s=self.d.suggest("가상OCR","NH",limit=1)
        self.assertTrue(s.ambiguous);self.assertFalse(s.auto_apply)
        self.assertEqual(len(self.d.suggest("가상OCR","NH").candidates),2)
    def test_issuer_scope(self):
        self.d.confirm("같은명","가상점 A","NH",confirmed=True)
        self.d.confirm("같은명","가상점 B","SAMSUNG",confirmed=True)
        self.assertTrue(self.d.suggest("같은명").ambiguous)
        self.assertEqual(len(self.d.suggest("같은명","NH").candidates),1)
    def test_unicode_collision(self):
        self.d.confirm("Café","가상 A",confirmed=True)
        self.d.confirm("Café","가상 B",confirmed=True)
        r=self.d.suggest("CAFÉ")
        self.assertTrue(r.ambiguous);self.assertEqual(len(r.candidates),2)
        self.assertEqual({e["original"] for e in self.d.entries()},{"Café","Café"})
    def test_fuzzy_is_never_confirmed(self):
        self.d.confirm("가상아파트","가상상점",confirmed=True)
        r=self.d.suggest("가상아파")
        self.assertEqual(r.candidates[0].relation,"similar")
        self.assertFalse(r.auto_apply)
        self.assertEqual(len(self.d.entries()),1)
    def test_blank_and_control_rejected(self):
        for v in ("", "   ", "A\x00B", "A\u200bB", "A\nB"):
            with self.assertRaises(DictionaryError):self.d.confirm(v,"가상점",confirmed=True)
        self.assertFalse(self.path.exists())
    def test_corrupt_preserved(self):
        bad=b"{not JSON"
        self.path.write_bytes(bad)
        with self.assertRaises(DictionaryError):self.d.entries()
        with self.assertRaises(DictionaryError):self.d.confirm("가상","가상점",confirmed=True)
        self.assertEqual(self.path.read_bytes(),bad)
    def test_duplicate_json_keys(self):
        self.path.write_text('{"version":1,"version":1,"entries":[]}',encoding="utf-8")
        with self.assertRaises(DictionaryError):self.d.entries()
    def test_atomic_failure_keeps_existing(self):
        self.d.confirm("가상","가상점",confirmed=True)
        before=self.path.read_bytes()
        with patch("merchant_dictionary.os.replace",side_effect=PermissionError("synthetic")):
            with self.assertRaises(DictionaryError):self.d.confirm("모의","모의점",confirmed=True)
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual(list(self.path.parent.glob("*.tmp")),[])
    def test_concurrent_lock_no_lost_write(self):
        self.d.confirm("가상","가상점",confirmed=True)
        ready,release=mp.Event(),mp.Event()
        p=mp.Process(target=hold_lock,args=(str(self.path),ready,release));p.start()
        try:
            self.assertTrue(ready.wait(10))
            with self.assertRaises(DictionaryError):self.d.confirm("모의","모의점",confirmed=True)
            self.assertEqual(len(self.d.entries()),1)
        finally:
            release.set();p.join(10)
            if p.is_alive():p.terminate();p.join()
        self.assertEqual(p.exitcode,0)
        self.d.confirm("모의","모의점",confirmed=True)
        self.assertEqual(len(self.d.entries()),2)
    @unittest.skipUnless(os.name=="nt","Windows path policy")
    def test_mock_remote_resolution_denied_on_init_read_and_save(self):
        # Mock only: no remote path is opened or resolved by the OS.
        remote=Path(r"\\mock.invalid\share\synthetic.json")
        with patch("pathlib.Path.resolve",return_value=remote):
            with self.assertRaises(DictionaryError):MerchantDictionary(self.path)
            with self.assertRaises(DictionaryError):self.d.entries()
            with self.assertRaises(DictionaryError):self.d.confirm("가상","가상점",confirmed=True)
        self.assertFalse(self.path.exists())
    def test_source_provenance_preserved(self):
        e=self.d.confirm("가상  OCR ","가상점","NH",confirmed=True,original_origin="source_linked")
        self.assertEqual(e["original"],"가상  OCR ")
        self.assertEqual(e["original_origin"],"source_linked")
        self.assertEqual(self.d.suggest("가상  OCR","NH").candidates[0].original_origin,"source_linked")
if __name__=="__main__":unittest.main()