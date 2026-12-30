"""Synthetic-only source replacement and snapshot regression tests."""
import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
from convert import snapshot_input,fingerprint
class SnapshotTests(unittest.TestCase):
    def test_normal_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);p=root/"input.pdf";p.write_bytes(b"synthetic")
            dest,signature=snapshot_input(p,root)
            self.assertEqual(dest.read_bytes(),b"synthetic")
            self.assertEqual(fingerprint(p),signature)
    def test_changed_snapshot_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);p=root/"input.pdf";p.write_bytes(b"synthetic")
            with patch("convert.fingerprint",side_effect=[b"snapshot",b"changed"]):
                with self.assertRaises(RuntimeError):snapshot_input(p,root)
if __name__=="__main__":unittest.main()
