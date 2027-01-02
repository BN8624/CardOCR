"""Synthetic GUI, real Rust XLSX, no OCR model/network guard bypass.

UI tests replace only the CLI process call with synthetic parsed JSON going
through the actual unchanged Rust executable. Windows runs the native HWND
WM_DROPFILES path; Linux CI tests the same queued callback and chooser.
"""
import gc
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest.mock import patch
import zipfile
import xml.etree.ElementTree as ET

import drop_app as app
from test_audit7_core_entry import CORE, fixture
from test_audit6_core_entry import cells

HEADERS = [
    "카드사", "카드번호(마스킹)", "이용일", "가맹점명", "승인번호", "이용금액",
    "취소 여부", "할부개월", "적요", "청구월", "할부회차", "당월 결제원금",
    "당월 수수료", "당월 결제금액", "결제 후 잔액", "혜택 구분", "혜택금액",
    "외화 통화", "외화 이용금액", "적립포인트", "거래 구분",
]
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def actual_core_adapter(args, notify, *, bad=False):
    """A real core invocation; only the OCR input is a synthetic JSON fixture."""
    assert CORE.is_file(), "Build the current Rust core first"
    assert args == app.conversion_args(Path(args[2]), Path(args[3]))
    assert Path(args[1]).name == "convert.py" and args[4:] == ["--issuer", "auto", "--review"] + (["--local-pdf", "--ask-year"] if sys.platform=="win32" else [])
    out = Path(args[3])
    data = fixture("NH")
    # Main's optional month and physical evidence gates remain authoritative.
    data["rows"][0].pop("printed_statement_month")
    data["rows"][0].pop("statement_month")
    data["rows"][0].pop("statement_month_basis")
    if bad:
        data["checks"][0]["expected"] += 1
        data["rows"][0]["field_issues"] = {"fee": ["Synthetic unreadable fee"]}
        data["rows"][0]["fee"] = None
        data["rows"][0]["billed_amount"] = None
    p = out.parent / "synthetic.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    notify("1/1")
    proc = subprocess.run([str(CORE), str(p), str(out), "--review"], capture_output=True,
                          encoding="utf-8", timeout=30)
    summary=json.loads(proc.stdout)
    summary["source_pdf_sha256"]=hashlib.sha256(Path(args[2]).read_bytes()).hexdigest()
    return proc.returncode, summary


def workbook_sheets(path):
    with zipfile.ZipFile(path) as z:
        return [s.attrib["name"] for s in ET.fromstring(z.read("xl/workbook.xml")).findall("m:sheets/m:sheet", NS)]


def assert_schema(test, path, review=False):
    values = cells(path)
    test.assertEqual([values[f"{chr(65+i)}1"][0] for i in range(21)], HEADERS)
    test.assertIsNone(values.get("J2", (None,))[0])
    test.assertEqual(values["F2"][0], "1000")
    test.assertIn("검토필요" if review else "거래내역", workbook_sheets(path))
    if review:
        test.assertIsNone(values.get("M2", (None,))[0])
        test.assertIsNone(values.get("N2", (None,))[0])
    else:
        test.assertEqual(values["L2"][0], "1000")
        test.assertEqual(values["M2"][0], "0")
        test.assertEqual(values["N2"][0], "1000")
    return values


def native_drop(ui, paths, *, zone=True):
    if sys.platform != "win32":
        # CI uses a documented callback-level synthetic event, not a claim
        # to have run Windows native drop.
        assert ui.drop is None
        ui.on_native_drop(tuple(map(str, paths)))
        return
    import ctypes as C
    from ctypes import wintypes as W
    from win_file_drop import Ancestor
    assert ui.drop is not None, "Native Windows hook must be installed"
    K = C.WinDLL("kernel32", use_last_error=True)
    U = C.WinDLL("user32", use_last_error=True)
    K.GlobalAlloc.argtypes = [W.UINT, C.c_size_t]
    K.GlobalAlloc.restype = W.HANDLE
    K.GlobalLock.argtypes = [W.HANDLE]
    K.GlobalLock.restype = C.c_void_p
    K.GlobalUnlock.argtypes = [W.HANDLE]
    K.GlobalFree.argtypes = [W.HANDLE]
    U.SendMessageW.argtypes = [W.HWND, W.UINT, C.c_size_t, C.c_ssize_t]
    U.SendMessageW.restype = C.c_ssize_t
    payload = struct.pack("<IiiII", 20, 0, 0, 0, 1) + ("\0".join(map(str, paths)) + "\0\0").encode("utf-16-le")
    h = K.GlobalAlloc(0x0002 | 0x0040, len(payload))
    assert h
    address = K.GlobalLock(h)
    if not address:
        K.GlobalFree(h)
        raise AssertionError("HDROP buffer lock failed")
    C.memmove(address, payload, len(payload))
    K.GlobalUnlock(h)
    hwnd = int(ui.zone.winfo_id()) if zone else int(Ancestor(ui.root.winfo_id(), 2))
    assert hwnd and any(hook[0] == hwnd for hook in ui.drop.hooks)
    # WM_DROPFILES must be sent to an app-owned HWND. DragFinish owns h.
    U.SendMessageW(hwnd, 0x233, h, 0)


def pump(root, condition, timeout=15):
    until = time.monotonic() + timeout
    while not condition():
        root.update()
        if time.monotonic() >= until:
            raise AssertionError("UI timed out")
        time.sleep(.01)


class DropTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name).resolve()
        self.pdf = self.dir / "가상 시험.pdf"
        shutil.copyfile(app.BASE / "synthetic" / "synthetic_ok.pdf", self.pdf)
        self.original = self.pdf.read_bytes()

    def tearDown(self):
        self.assertEqual(self.pdf.read_bytes(), self.original)
        self.assertFalse(list(self.dir.glob(".cardocr-*")))
        self.tmp.cleanup()

    def test_real_core_full_output_and_review_no_clobber(self):
        normal = self.dir / (self.pdf.stem + "_변환.xlsx")
        review = app.expected_review(normal)
        normal.write_bytes(b"existing-normal")
        review.write_bytes(b"existing-review")
        with patch.object(app, "run_cli", side_effect=actual_core_adapter):
            good = app.convert_selected(self.pdf)
        self.assertEqual(good[0].name, self.pdf.stem + "_변환 (2).xlsx")
        self.assertFalse(good[1])
        assert_schema(self, good[0])
        with patch.object(app, "run_cli", side_effect=lambda a,n: actual_core_adapter(a,n,bad=True)):
            bad = app.convert_selected(self.pdf)
        self.assertTrue(bad[1])
        self.assertEqual(bad[0].name, self.pdf.stem + "_변환 (3)_검토필요.xlsx")
        assert_schema(self, bad[0], True)
        self.assertEqual(normal.read_bytes(), b"existing-normal")
        self.assertEqual(review.read_bytes(), b"existing-review")
        self.assertFalse((self.dir / (self.pdf.stem + "_변환 (3).xlsx")).exists())

    def test_explicit_strict_trial_args_unchanged(self):
        self.assertEqual(app.conversion_args(self.pdf,self.dir/"out.xlsx",strict_trial=True)[4:],["--issuer","auto","--review"])

    def test_long_unicode_source_name_normal_review_repeat(self):
        # A legal source basename whose longer output suffix would overflow
        # NTFS's UTF-16 component limit (or the POSIX byte limit).
        stem = "가" * (251 if sys.platform == "win32" else 83)
        source = self.dir / (stem + ".pdf")
        shutil.copyfile(self.pdf, source)
        original = source.read_bytes()
        with patch.object(app, "run_cli", side_effect=actual_core_adapter):
            normal = app.convert_selected(source)[0]
        prior = normal.read_bytes()
        with patch.object(app, "run_cli",
                         side_effect=lambda a,n: actual_core_adapter(a,n,bad=True)):
            review = app.convert_selected(source)[0]
        self.assertTrue(review.name.endswith("(2)" + app.REVIEW_SUFFIX))
        self.assertNotEqual(normal, review)
        self.assertEqual(normal.read_bytes(),prior)
        self.assertEqual(source.read_bytes(),original)
        assert_schema(self, normal)
        assert_schema(self, review, True)

    def test_separate_output_folder_and_review_name_reservation(self):
        dest = self.dir / "out"
        dest.mkdir()
        old = dest / (self.pdf.stem + "_변환_검토필요.xlsx")
        old.write_bytes(b"reserved")
        with patch.object(app, "run_cli", side_effect=actual_core_adapter):
            result = app.convert_selected(self.pdf, folder=dest)
        self.assertEqual(result[0].parent, dest)
        self.assertEqual(result[0].name, self.pdf.stem + "_변환 (2).xlsx")
        self.assertEqual(old.read_bytes(), b"reserved")
        self.assertFalse(list(self.dir.glob("*.xlsx")))

    def test_unexpected_result_path_or_status_never_published(self):
        def dishonest(a, n):
            rc, summary = actual_core_adapter(a, n)
            summary["output"] = str(Path(a[3]).parent / ".." / "other.xlsx")
            return rc, summary
        with patch.object(app, "run_cli", side_effect=dishonest):
            with self.assertRaises(ValueError):
                app.convert_selected(self.pdf)
        def mixed(a,n):
            rc, summary = actual_core_adapter(a,n,bad=True)
            return 0, summary
        with patch.object(app, "run_cli", side_effect=mixed):
            with self.assertRaises(ValueError):
                app.convert_selected(self.pdf)
        self.assertFalse(list(self.dir.glob("*.xlsx")))

    def test_failed_or_interrupted_cli_never_publishes_staged_workbook(self):
        existing = self.dir / (self.pdf.stem + "_변환.xlsx")
        existing.write_bytes(b"existing")
        def interrupted(args, notify):
            actual_core_adapter(args, notify)
            raise RuntimeError("Synthetic interruption after workbook write")
        def failed(args, notify):
            rc, summary = actual_core_adapter(args, notify)
            return 1, summary
        for runner in (interrupted, failed):
            with patch.object(app, "run_cli", side_effect=runner):
                with self.assertRaises((ValueError, RuntimeError)):
                    app.convert_selected(self.pdf)
            self.assertEqual(existing.read_bytes(), b"existing")
            self.assertEqual(list(self.dir.glob("*.xlsx")), [existing])
            self.assertFalse(list(self.dir.glob(".cardocr-*")))

    def test_local_source_binding_rejects_stale_or_mutated_result(self):
        if sys.platform!="win32":return
        source=self.dir/"synthetic-copy.pdf";shutil.copyfile(self.pdf,source)
        def stale(args,notify):
            rc,summary=actual_core_adapter(args,notify)
            summary["source_pdf_sha256"]="0"*64
            return rc,summary
        def changed(args,notify):
            rc,summary=actual_core_adapter(args,notify)
            source.write_bytes(b"synthetic changed")
            return rc,summary
        for runner in (stale,changed):
            with patch.object(app,"run_cli",side_effect=runner):
                with self.assertRaises(ValueError):app.convert_selected(source)
            self.assertFalse(list(self.dir.glob("*.xlsx")))
            self.assertFalse(list(self.dir.glob(".cardocr-*")))

    def test_atomic_collision_race_never_replaces(self):
        stage = self.dir / "stage.xlsx"
        stage.write_bytes(b"generated")
        which = "rename" if sys.platform == "win32" else "link"
        real = getattr(os, which)
        created = []
        def competitor(src, dst):
            if not created:
                Path(dst).write_bytes(b"other-process")
                created.append(Path(dst))
            return real(src, dst)
        with patch.object(app.os, which, side_effect=competitor):
            output = app.publish_unique(stage, self.pdf, self.dir, False)
        self.assertEqual(created[0].read_bytes(), b"other-process")
        self.assertEqual(output.read_bytes(), b"generated")
        self.assertTrue(output.name.endswith("(2).xlsx"))

    def test_bad_paths_no_cli(self):
        nonpdf = self.dir / "wrong.txt"
        nonpdf.write_text("synthetic", encoding="utf-8")
        pdf_dir = self.dir / "folder.pdf"
        pdf_dir.mkdir()
        child = self.dir / "child"
        child.mkdir()
        with patch.object(app, "run_cli") as runner:
            for path in (nonpdf, pdf_dir, self.dir / "missing.pdf",
                         child / ".." / self.pdf.name, Path("relative.pdf")):
                with self.subTest(path=path.name), self.assertRaises((ValueError,OSError)):
                    app.convert_selected(path)
            runner.assert_not_called()
        self.assertFalse(list(self.dir.glob("*.xlsx")))

    def test_chooser_native_drop_shared_start_busy_and_invalid(self):
        root = tk.Tk()
        root.withdraw()
        ui = None
        entered = threading.Event()
        release = threading.Event()
        calls = []
        second = self.dir / "두번째.pdf"
        shutil.copyfile(self.pdf, second)
        second_original = second.read_bytes()
        def core_adapter(args, notify):
            calls.append(args)
            if len(calls) == 1:
                entered.set()
                if not release.wait(10):
                    raise RuntimeError("test worker timed out")
            return actual_core_adapter(args,notify,bad=len(calls)==2)
        try:
            ui = app.DropApp(root)
            with patch.object(app,"run_cli",side_effect=core_adapter), patch.object(
                app.filedialog,"askopenfilename",return_value=str(self.pdf)) as chooser:
                # One click starts a conversion directly; no start/confirm button.
                ui.choose()
                pump(root, entered.is_set)
                self.assertTrue(ui.running)
                ui.choose()
                chooser.assert_called_once()
                if sys.platform=="win32":
                    import win_file_drop
                    with patch.object(win_file_drop,"Finish",wraps=win_file_drop.Finish) as finish:
                        native_drop(ui,[second])
                        native_drop(ui,[second, self.pdf],zone=False)
                        self.assertEqual(finish.call_count,2)
                else:
                    native_drop(ui,[second])
                    native_drop(ui,[second, self.pdf],zone=False)
                pump(root,lambda:ui.BUSY_DROP_NOTICE in ui.status.get())
                self.assertEqual(ui.status.get().count(ui.BUSY_DROP_NOTICE),1)
                self.assertFalse(ui.drop_pending)
                self.assertFalse(ui.submit((second,)))
                self.assertEqual(len(calls),1)
                release.set()
                pump(root,lambda:not ui.running)
                self.assertEqual(len(calls),1)
                first_output=ui.last
                self.assertIn(ui.BUSY_DROP_NOTICE,ui.status.get())
                assert_schema(self,first_output)
                self.assertEqual(str(ui.open_button["state"]),"normal")
                # Invalid/multi drop: no conversion and no stale queued actions.
                native_drop(ui,[self.pdf,second],zone=False)
                pump(root,lambda:not ui.drop_pending)
                self.assertEqual(len(calls),1)
                native_drop(ui,[self.dir/"wrong.txt"])
                pump(root,lambda:not ui.drop_pending)
                self.assertEqual(len(calls),1)
                # Two pending native messages produce just one worker.
                native_drop(ui,[self.pdf],zone=False)
                native_drop(ui,[second])
                pump(root,lambda:not ui.drop_pending and not ui.running)
                self.assertEqual(len(calls),2)
                self.assertEqual(calls[0][0:3],calls[1][0:3])
                self.assertEqual(calls[0][4:],calls[1][4:])
                self.assertTrue(ui.last.name.endswith("_검토필요.xlsx"))
                self.assertIn("검토필요",ui.status.get())
                self.assertNotIn(ui.BUSY_DROP_NOTICE,ui.status.get())
                assert_schema(self,ui.last,True)
                self.assertTrue(first_output.is_file())
                self.assertEqual(second.read_bytes(),second_original)
        finally:
            release.set()
            if ui:
                pump(root,lambda:not ui.running and not ui.drop_pending)
                ui.close()
            else:
                root.destroy()
            # Release the test-only, destroyed Tcl interpreter on its owner
            # thread before another synthetic worker is started.
            del ui, root
            gc.collect()

    QUESTIONS = [dict(pages=[1, 8], first="12-03", last="01-05", auto=2027, years=[2027, 2026, 2025]),
                 dict(pages=[10, 10], first="01-06", last="01-30", auto=None, years=[2027, 2026])]

    def test_year_question_choices_and_every_way_to_answer(self):
        import year_dialog
        self.assertEqual([year_dialog.choices(q) for q in self.QUESTIONS], [
            [("자동 (2026년 12월~2027년 1월)", None), ("2025년 12월~2026년 1월", 2026), ("2024년 12월~2025년 1월", 2025)],
            [("빈칸으로 두기", None), ("2027년 1월", 2027), ("2026년 1월", 2026)]])
        root = tk.Tk()
        root.withdraw()
        try:
            def opened(seconds=60, questions=self.QUESTIONS):
                got = []
                return got, year_dialog.YearDialog(root, "가상.pdf", questions, got.append, seconds)
            got, ui = opened()
            ui.boxes[0].current(1)
            ui.button.invoke()
            ui.finish()
            self.assertEqual(got, [[2026, None]])
            got, ui = opened()
            ui.boxes[0].current(1)
            ui.dismiss()
            self.assertEqual(got, [[None, None]])
            got, ui = opened(1)
            pump(root, lambda: got)
            self.assertEqual(got, [[None, None]])
            got, ui = opened()
            self.assertIn("60초 동안 답이 없으면 자동으로 정합니다", ui.note["text"])
            ui.tick()
            self.assertIn("59초", ui.note["text"])
            ui.restart()
            self.assertIn("60초", ui.note["text"])
            ui.dismiss()
            got, ui = opened(questions=self.QUESTIONS[1:] * 12)
            self.assertIn("빈칸으로 둡니다", ui.note["text"])
            ui.finish()
            self.assertEqual(got, [[None] * 12])
        finally:
            root.destroy()
            gc.collect()

    def test_converter_question_is_answered_through_the_window(self):
        code = ("import sys,json;sys.path.insert(0,sys.argv[1]);import convert;"
                "print(json.dumps(dict(got=convert.ask_year(json.loads(sys.argv[2])))))")
        args = [sys.executable, "-c", code, str(Path(app.__file__).parent), json.dumps(self.QUESTIONS)]
        root = tk.Tk()
        root.withdraw()
        ui = app.DropApp(root)
        seen = []
        try:
            def convert(src, notify, **_):
                seen.append(app.run_cli(args, notify)[1]["got"])
                raise ValueError("Synthetic stop")
            with patch.object(app, "convert_selected", side_effect=convert):
                self.assertTrue(ui.submit((self.pdf,)))
                pump(root, lambda: ui.question)
                ui.close()
                self.assertTrue(ui.running)
                ui.question.boxes[0].current(2)
                ui.question.button.invoke()
                pump(root, lambda: not ui.running)
            self.assertEqual(seen, [[2025, None]])
            self.assertIsNone(ui.question)
        finally:
            ui.close()
            del ui, root
            gc.collect()

    def test_initial_message_matches_local_or_strict_mode(self):
        for strict in (False,True):
            root=tk.Tk()
            root.withdraw()
            ui=app.DropApp(root,strict_trial=strict)
            try:
                if strict and sys.platform=="win32":
                    self.assertIn("동봉 가상 PDF",ui.status.get())
                else:
                    self.assertIn("로컬 PDF",ui.status.get())
                    self.assertNotIn("동봉 가상 PDF",ui.status.get())
            finally:
                ui.close()
                del ui,root
                gc.collect()

    def test_worker_failure_is_not_success(self):
        root = tk.Tk()
        root.withdraw()
        ui = None
        try:
            ui = app.DropApp(root)
            with patch.object(app,"run_cli",return_value=(1,{"errors":["Synthetic gate blocked"],"output":None})):
                native_drop(ui,[self.pdf])
                pump(root,lambda:not ui.drop_pending and not ui.running)
                self.assertIn("Synthetic gate blocked",ui.status.get())
                self.assertIsNone(ui.last)
                self.assertEqual(str(ui.open_button["state"]),"disabled")
                self.assertFalse(list(self.dir.glob("*.xlsx")))
        finally:
            if ui:
                ui.close()
            else:
                root.destroy()
            # Release the test-only, destroyed Tcl interpreter on its owner
            # thread before another synthetic worker is started.
            del ui, root
            gc.collect()


if __name__=="__main__":
    unittest.main(verbosity=2)
