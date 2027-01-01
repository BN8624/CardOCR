"""Synthetic tests for Shinhan-only joined card/merchant OCR evidence.

No real statements, images, or merchant names are used here.
"""
import copy
import unittest
from types import SimpleNamespace

import shinhan_parser
from card_table import field, name_field, source_val, start


def token(text="본인312샘플상점", score=.99, x0=.115, x1=.26,
          y=.4, y0=None, y1=None, canvas=True):
    return dict(t=text, s=score, x0=x0, x1=x1, x=(x0+x1)/2,
                y=y, y0=y-.004 if y0 is None else y0,
                y1=y+.004 if y1 is None else y1,
                source_box_on_canvas=canvas)


class JoinedMerchant(unittest.TestCase):
    def setUp(self):
        self.y = .4
        self.cols = {"card": (.08, .16), "merchant": (.16, .36),
                     "principal": (.36, .46)}
        self.row = {
            "card": ["본인312", .99, "본인312", .99],
            "merchant": ["", 0., "샘플상점", .99],
            "principal": ["1200", .99, "1200", .99],
        }
        self.tab = SimpleNamespace(img=object(), ts=[token()], h=1000, w=1000)
        self.neighbors = [.4]

    def recover(self):
        return shinhan_parser._recover_joined_merchant(
            self.tab, self.y, self.cols, self.row, self.neighbors, dy=.0065)

    def test_joined_token_agrees_with_independent_crop(self):
        original = copy.deepcopy(self.row)
        recovered = self.recover()
        self.assertIsNotNone(recovered)
        self.assertEqual(recovered[0], "샘플상점")
        self.assertEqual(recovered[2], "샘플상점")
        self.assertEqual(self.row, original)
        report = start("SHINHAN", "synthetic")
        self.assertEqual(name_field(report, recovered, "merchant"), "샘플상점")
        self.assertFalse(report["errors"])

    def test_one_missing_alias_character_only(self):
        self.tab.ts = [token("본인31샘플상점")]
        self.assertIsNotNone(self.recover())
        self.tab.ts = [token("본인3샘플상점")]
        self.assertIsNone(self.recover())

    def test_exact_masked_alias(self):
        self.row["card"] = ["본인3*", .99, "본인3*", .99]
        self.tab.ts = [token("본인3*샘플상점")]
        self.assertIsNotNone(self.recover())

    def test_card_page_absent_but_independent_card_crop_agrees(self):
        self.row["card"] = ["", 0., "본인312", .99]
        original = copy.deepcopy(self.row)
        self.assertIsNotNone(self.recover())
        self.assertEqual(self.row, original)  # Never fill the card field.

    def test_digit_at_merchant_boundary_is_ambiguous(self):
        self.row["merchant"][2] = "3샘플상점"
        self.tab.ts = [token("본인3123샘플상점")]
        self.assertIsNone(self.recover())
    def test_merchant_disagreement_never_recovers(self):
        self.tab.ts = [token("본인312다른상점")]
        self.assertIsNone(self.recover())
        self.row["merchant"][2] = ""
        self.assertIsNone(self.recover())

    def test_missing_or_conflicting_card_evidence(self):
        for card in (["", 0., "", -1.],
                     ["본인312", .99, "가족312", .99],
                     ["본인312", .99, "본인999", .99]):
            with self.subTest(card=card):
                self.row["card"] = card
                self.assertIsNone(self.recover())

    def test_confidence_floor_on_each_evidence(self):
        self.tab.ts = [token(score=.729)]
        self.assertIsNone(self.recover())
        self.tab.ts = [token()]
        for key, index in (("card", 1), ("card", 3), ("merchant", 3)):
            with self.subTest(key=key, index=index):
                old = self.row[key][index]
                self.row[key][index] = .729
                self.assertIsNone(self.recover())
                self.row[key][index] = old

    def test_exact_confidence_floor_is_not_lowered(self):
        self.tab.ts = [token(score=.73)]
        self.row["card"][1] = self.row["card"][3] = .73
        self.row["merchant"][3] = .73
        self.assertIsNotNone(self.recover())
    def test_nonfinite_confidence_rejected(self):
        for bad_score in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(score=bad_score):
                self.tab.ts = [token(score=bad_score)]
                self.assertIsNone(self.recover())
        self.tab.ts = [token()]
        self.row["merchant"][3] = float("nan")
        self.assertIsNone(self.recover())
    def test_clipped_and_other_rows_rejected(self):
        for bad in (token(canvas=False), token(x0=-.01),
                    token(x0=.165), token(x1=.37),
                    token(y=.42), token(y0=.38), token(y1=.42)):
            with self.subTest(bad=bad):
                self.tab.ts = [bad]
                self.assertIsNone(self.recover())

    def test_adjacent_row_and_ambiguous_tokens_rejected(self):
        self.neighbors = [.4, .405]
        self.assertIsNone(self.recover())
        self.neighbors = [.4]
        self.tab.ts = [token(), token("샘플상점", x0=.18, x1=.25)]
        self.assertIsNone(self.recover())
        self.tab.ts = [token(), token("본인312샘플상점", x0=.12, x1=.27)]
        self.assertIsNone(self.recover())

    def test_box_reaches_neighbor_center_outside_crop(self):
        # The center still belongs to this row, but the original box does not.
        for other, y0, y1 in ((.408, .391, .409), (.392, .391, .409)):
            with self.subTest(other=other):
                self.neighbors = [.4, other]
                self.tab.ts = [token(y0=y0, y1=y1)]
                self.assertIsNone(self.recover())

    def test_tall_joined_box_and_distinct_neighbor_are_allowed(self):
        self.neighbors = [.38, .4, .42]
        self.tab.ts = [token(y0=.392, y1=.408),
                       token("Other", x0=.18, x1=.24, y=.415,
                             y0=.409, y1=.421)]
        # A tall, centered box may extend outside the crop, but the other
        # token has unique ownership and does not touch the joined box.
        self.assertIsNotNone(self.recover())
    def test_other_source_box_overlaps_joined_box_outside_crop(self):
        self.neighbors = [.38, .4, .42]
        self.tab.ts = [token(y0=.394, y1=.408),
                       token("Other", x0=.18, x1=.24, y=.410,
                             y0=.407, y1=.413)]
        self.assertIsNone(self.recover())
    def test_existing_full_page_value_not_overwritten(self):
        self.row["merchant"][0:2] = ["기존상점", .99]
        self.assertIsNone(self.recover())
        self.assertEqual(self.row["merchant"][0], "기존상점")

    def test_no_raster_or_source_never_uses_crop_alone(self):
        self.tab.img = None
        self.assertIsNone(self.recover())
        self.tab.img = object()
        self.tab.ts = []
        self.assertIsNone(self.recover())
        report = start("KB", "synthetic")
        name_field(report, self.row["merchant"], "merchant")
        self.assertTrue(report["errors"])

    def test_shared_source_filter_remains_strict(self):
        # A generic caller (including KB) must not silently gain Shinhan's exception.
        self.assertEqual(source_val(self.tab.ts, self.y, *self.cols["merchant"], .0065), ("", 0.))


class JoinedMerchantParserIntegration(unittest.TestCase):
    """Exercise the Shinhan call site with synthetic raster and injected crop OCR."""
    def parse(self, crop):
        from unittest.mock import patch
        from test_shinhan_kb import synthetic_sh
        from test_shinhan_subtotal_faint_fee import SyntheticRaster
        d = synthetic_sh()
        ts = d["pages"][0]["tokens"]
        ts[:] = [t for t in ts if not (
            abs((t["box"][1]+t["box"][3])/2000-.135) < .002
            and .115 < (t["box"][0]+t["box"][2])/2000 < .30)]
        ts.append(dict(text="본인123샘플상점", score=.99,
                       box=[120, 131, 280, 139]))

        class RasterWithIndependentCrop(SyntheticRaster):
            def cells(self, ys, cols, dy):
                out = super().cells(ys, cols, dy)
                for y, row in zip(ys, out):
                    if abs(y-.135) < .002:
                        row["card"][2:] = ["본인123", .98]
                        row["merchant"][2:] = [crop, .98]
                return out

        with patch.object(shinhan_parser, "Table", RasterWithIndependentCrop):
            return shinhan_parser.parse(d)

    def test_joined_merchant_only_when_reads_agree(self):
        ok = self.parse("샘플상점")
        self.assertEqual(ok["rows"][0]["merchant"], "샘플상점")
        self.assertNotIn("merchant", ok["rows"][0]["field_issues"])
        self.assertEqual([r["billed_principal"] for r in ok["rows"]], [200, 100])
        bad = self.parse("다른상점")
        self.assertIn("merchant", bad["rows"][0]["field_issues"])
        self.assertTrue(bad["errors"])

if __name__ == "__main__":
    unittest.main()
