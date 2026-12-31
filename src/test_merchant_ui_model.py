"""Actual Tk widget entrypoint with synthetic data; no screen interaction."""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import tkinter as tk
from merchant_dictionary_ui import open_dialog
from merchant_dictionary import MerchantDictionary
class WidgetTests(unittest.TestCase):
    def setUp(self):
        self.root=tk.Tk();self.root.withdraw()
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"dictionary.json"
    def tearDown(self):
        self.root.destroy();self.tmp.cleanup()
    def fresh(self,raw=None,issuer=None):
        d=open_dialog(self.root,raw,issuer,self.path)
        d.window.withdraw();self.root.update_idletasks()
        return d
    def test_dialog_cancel_never_writes(self):
        d=self.fresh()
        self.assertEqual(d.original.get(),"")
        d.original.set("가상 OCR");d.correction.set("가상 상호")
        d.cancel_button.invoke()
        self.assertFalse(self.path.exists())
    def test_explicit_yes_and_no(self):
        d=self.fresh("가상 OCR","NH")
        self.assertEqual(d.original.get(),"가상 OCR")
        self.assertEqual(str(d.original_entry.cget("state")),"readonly")
        self.assertEqual(d.issuer.get(),"농협")
        d.correction.set("가상 상호")
        with patch("merchant_dictionary_ui.messagebox.askyesno",return_value=False):
            d.confirm_button.invoke()
        self.assertFalse(self.path.exists())
        with patch("merchant_dictionary_ui.messagebox.askyesno",return_value=True) as ask:
            d.confirm_button.invoke()
        self.assertIn("가상 OCR",ask.call_args.args[1]);self.assertIn("가상 상호",ask.call_args.args[1]);self.assertIn("농협",ask.call_args.args[1])
        self.assertEqual(MerchantDictionary(self.path).entries()[0]["source"],"user_confirmed")
        self.assertEqual(MerchantDictionary(self.path).entries()[0]["original_origin"],"source_linked")
        d.cancel_button.invoke()
    def test_candidate_is_not_saved(self):
        m=MerchantDictionary(self.path)
        m.confirm("가상 OCR","가상 A",confirmed=True);m.confirm("가상 OCR","가상 B",confirmed=True)
        before=self.path.read_bytes()
        d=self.fresh("가상 OCR")
        d.search_button.invoke()
        self.assertEqual(d.listbox.size(),2)
        self.assertEqual(d.correction.get(),"")
        d.listbox.selection_set(0);d.choose_button.invoke()
        self.assertIn(d.correction.get(),("가상 A","가상 B"))
        self.assertEqual(before,self.path.read_bytes())
        d.original.set("다른 원문")
        self.assertEqual(d.listbox.size(),0);self.assertEqual(d.correction.get(),"")
        d.cancel_button.invoke()
        self.assertEqual(before,self.path.read_bytes())
    def test_source_linked_original_is_immutable(self):
        d=self.fresh("  가상 OCR  ","NH")
        self.assertEqual(d.original.get(),"  가상 OCR  ")
        self.assertEqual(str(d.original_entry.cget("state")),"readonly")
        d.original.set("변조된 원문");d.correction.set("가상 상호")
        with patch("merchant_dictionary_ui.messagebox.askyesno",return_value=True) as ask:
            d.confirm_button.invoke()
            ask.assert_not_called()
        self.assertFalse(self.path.exists());d.cancel_button.invoke()
        manual=self.fresh()
        self.assertEqual(str(manual.original_entry.cget("state")),"normal")
        manual.cancel_button.invoke()
if __name__=="__main__":unittest.main()