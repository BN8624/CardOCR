import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

import hyundai_merchant as M
from hyundai_compact_money import _DIAGNOSTIC


class AgreementTests(unittest.TestCase):
    def test_windows_must_repeat_the_read_ignoring_spaces(self):
        self.assertEqual(M.agreed(("가상 상점", "가상상정"), ["가상상점", ""]), "가상 상점")
        self.assertEqual(M.agreed(("가상상정", "가상상점"), ["가상상점"]), "가상상점")

    def test_same_engine_agreement_is_not_evidence(self):
        self.assertIsNone(M.agreed(("가상공탕", "가상공탕"), ["가상곰탕", "가상곰탕"]))

    def test_empty_or_two_different_matches_stay_blank(self):
        self.assertIsNone(M.agreed(("", None), ["", ""]))
        self.assertIsNone(M.agreed(("가상하나", "가상두리"), ["가상하나", "가상두리"]))


class LaneTests(unittest.TestCase):
    words = [dict(text="상점", x=60, y=5, w=20, h=10), dict(text="가상", x=35, y=5, w=20, h=10),
             dict(text="9,900", x=150, y=5, w=30, h=10)]

    def strip(self, *marks):
        im = np.full((20, 200), 255, np.uint8)
        im[6:14, 36:54] = 0
        im[6:14, 61:79] = 0
        for a, b in marks:
            im[6:14, a:b] = 0
        return im

    def test_only_the_merchant_lane_is_read_in_order(self):
        self.assertEqual(M.lane_text(self.words, 30, 130), "가상상점")

    def test_unread_detached_mark_is_detected(self):
        self.assertFalse(M.uncovered_ink(self.strip((150, 180)), 30, 130, self.words))
        self.assertTrue(M.uncovered_ink(self.strip((100, 110)), 30, 130, self.words))
        self.assertTrue(M.uncovered_ink(self.strip(), 30, 130, []))


class AttachTests(unittest.TestCase):
    def run_attach(self, windows, issues=(_DIAGNOSTIC,), local=True):
        from ocr_worker import _windows_local_mode
        strip = np.full((1000, 200), 255, np.uint8)
        strip[496:504, 36:79] = 0
        row = dict(physical_row_id="1:compact:0", source_y=.5, merchant="가상 상점",
                   field_issues={"merchant": list(issues), "date": ["x"]})
        token = _windows_local_mode.set(local)
        try:
            with tempfile.TemporaryDirectory() as tmp, \
                    patch.object(M.sys, "platform", "win32"), \
                    patch.object(M, "_render", return_value={d: strip for d in M._DPIS}), \
                    patch.object(M, "read_windows", side_effect=windows), \
                    patch("card_table.page_tokens", return_value=[]), \
                    patch("hyundai_compact_money.summary_rows", return_value=[]), \
                    patch("hyundai_compact_money.row_window", return_value=(490, 510)), \
                    patch("hyundai_compact_money.lanes", return_value={"merchant": (.15, .65)}), \
                    patch("hyundai_compact_money._read_crops", return_value=[("가상상정", .9)]):
                header = {"merchant": dict(y=.1)}
                found = M.windows_rows({"_source_pdf_bytes": b"x"},
                                       dict(page=1, image_path=str(Path(tmp) / "p.png")), header, [row])
                M.attach(header, [row], {}, found)
        finally:
            _windows_local_mode.reset(token)
        return row

    @staticmethod
    def reads(text):
        return lambda images: {n: [dict(text=text, x=36, y=6, w=43, h=8)] for n in images[1]}

    def test_agreement_clears_only_the_merchant_issue(self):
        row = self.run_attach(self.reads("가상상점"))
        self.assertEqual(row["merchant"], "가상 상점")
        self.assertEqual(row["field_issues"], {"date": ["x"]})
        self.assertEqual(row["confirmed_fields"], ["merchant"])

    def test_disagreement_or_missing_windows_ocr_keeps_the_issue(self):
        for reader in (self.reads("가상상정점"), lambda images: {}):
            row = self.run_attach(reader)
            self.assertEqual(row["field_issues"]["merchant"], [_DIAGNOSTIC])
            self.assertNotIn("confirmed_fields", row)

    def test_other_merchant_conflict_is_never_cleared(self):
        row = self.run_attach(self.reads("가상상점"), issues=(_DIAGNOSTIC, "충돌"))
        self.assertEqual(row["field_issues"]["merchant"], [_DIAGNOSTIC, "충돌"])

    def test_outside_windows_local_mode_nothing_runs(self):
        def fail(images):
            raise AssertionError("must not run")
        row = self.run_attach(fail, local=False)
        self.assertEqual(row["field_issues"]["merchant"], [_DIAGNOSTIC])


if __name__ == "__main__":
    unittest.main()
