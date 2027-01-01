import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

import shinhan_merchant as M

MISSING, LOW = "전체 페이지 판독 누락", "재판독 불일치/저신뢰"


class ShinhanMerchantTests(unittest.TestCase):
    def item(self, n, crop, score=.99, issues=(), merchant=None, kind="일시불"):
        strip = np.full((20, 200), 255, np.uint8)
        strip[6:14, 36:79] = 0
        row = dict(merchant=crop if merchant is None else merchant, type=kind,
                   field_issues={"merchant": list(issues)} if issues else {})
        return dict(row=row, loc=f"1쪽 {n}행", crop=crop, score=score, lane=(.15, .65),
                    folder="unused", strip=strip)

    def resolve(self, items, windows):
        """windows: text per item, or None when that row was not read."""
        result = {"errors": [f"{i['loc']} 가맹점 {r}" for i in items
                             for r in i["row"]["field_issues"].get("merchant", [])] + ["1쪽 1행 원금 x"]}

        def read(images):
            out = {}
            for name in images[1]:
                text, scale = windows[int(name[:4])], int(name[5])
                if text is not None:
                    out[name] = [dict(text=text, x=36 * scale, y=6 * scale, w=43 * scale, h=8 * scale)]
            return out
        with patch.object(M, "read_windows", side_effect=read):
            M.resolve(result, [items])
        return result["errors"]

    def test_windows_agreement_recovers_the_crop_and_its_errors_only(self):
        item = self.item(1, "가상 상점", issues=(MISSING, LOW), merchant="")
        errors = self.resolve([item], ["가상상점"])
        self.assertEqual(item["row"]["merchant"], "가상 상점")
        self.assertEqual(item["row"]["field_issues"], {})
        self.assertEqual(errors, ["1쪽 1행 원금 x"])

    def test_disagreement_or_low_score_stays_blank(self):
        for score, text in ((.99, "가상상정"), (.70, "가상상점"), (.99, "")):
            item = self.item(1, "가상상점", score=score, issues=(MISSING,))
            errors = self.resolve([item], [text])
            self.assertEqual(item["row"]["field_issues"]["merchant"], [MISSING])
            self.assertIn(f"1쪽 1행 가맹점 {MISSING}", errors)

    def test_exact_name_confirmed_elsewhere_recovers_a_strong_crop(self):
        for score, cleared in ((.96, True), (.94, False)):
            items = [self.item(1, "가상상점"), self.item(2, "가상상점", score, (MISSING,))]
            self.resolve(items, ["가상상점", "가상상정"])
            self.assertEqual("merchant" not in items[1]["row"]["field_issues"], cleared)

    def test_two_reads_of_one_engine_do_not_make_a_known_name(self):
        items = [self.item(1, "가상공탕"), self.item(2, "가상공탕", issues=(MISSING,))]
        errors = self.resolve(items, ["가상곰탕", "가상곰탕"])
        self.assertEqual(items[0]["row"]["field_issues"]["merchant"], [M._UNCONFIRMED])
        self.assertEqual(items[1]["row"]["field_issues"]["merchant"], [MISSING])
        self.assertIn(f"1쪽 1행 가맹점 {M._UNCONFIRMED}", errors)

    def test_other_issue_is_never_cleared(self):
        item = self.item(1, "가상상점", issues=(MISSING, "충돌"))
        self.resolve([item], ["가상상점"])
        self.assertEqual(item["row"]["field_issues"]["merchant"], [MISSING, "충돌"])

    def test_without_windows_ocr_the_previous_result_is_unchanged(self):
        items = [self.item(1, "가상상점"), self.item(2, "가상두리", issues=(MISSING,))]
        before = [dict(i["row"], field_issues=dict(i["row"]["field_issues"])) for i in items]
        self.resolve(items, [None, None])
        self.assertEqual([i["row"] for i in items], before)

    def test_annual_fee_and_text_only_pages_are_not_collected(self):
        tab = SimpleNamespace(img=np.zeros((1000, 200), np.uint8), h=1000, w=200)
        page, cell = dict(image_path="x/p.png"), ["", 0., "가상상점", .99]
        args = lambda t, p, kind: M.collect(t, p, .5, (.1, .3), dict(type=kind), "1쪽 1행", cell)
        self.assertIsNotNone(args(tab, page, "일시불"))
        self.assertIsNone(args(tab, page, "연회비"))
        self.assertIsNone(args(tab, {}, "일시불"))
        self.assertIsNone(args(SimpleNamespace(img=None), page, "일시불"))


if __name__ == "__main__":
    unittest.main()
