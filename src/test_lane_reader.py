import tempfile
import types
import unittest
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

import dispatch
import lane_attach as A
import lane_reader as L
import name_evidence as N
import ocr_worker as W

WIDTH, HEIGHT = 2480, 3508
SAMSUNG = L.PROFILES["SAMSUNG"]["detail"][1]
ROWS = [("10.15", "본인001", "가상상점", "12,000", "11,940"), ("10.16", "본인001", "가상약국", "32,000", "31,840"),
        ("10.17", "본인001", "가상식당", "20,000", "19,900"), ("10.18", "본인001", "가상마트", "42,000", "41,790"),
        ("10.19", "본인001", "가상서점", "4,000", "4,000")]
X = dict(date=("l", .055), card=("l", .096), merchant=("l", .157), original_amount=("r", .424), billed_principal=("r", .599))


def token(text, edge, x, y, size=.006):
    w = size * len(text)
    x0 = x if edge == "l" else x - w
    return dict(text=text, score=.99, box=[int(x0 * WIDTH), int((y - .003) * HEIGHT), int((x0 + w) * WIDTH), int((y + .003) * HEIGHT)])


def samsung_page(rows=ROWS, total=None, shift=0., heading=True, start=.30):
    tokens = []
    if heading:
        tokens += [token("[일시불/할부 이용기간]2026년 10월 14일-2026년 11월 13일", "l", .05, .10, .004),
                   token("이용일", "l", .055, .28), token("가맹점", "l", .2, .28), token("이용금액", "l", .38, .28)]
    for i, row in enumerate(rows):
        for (edge, x), text in zip(X.values(), row):
            tokens.append(token(text, edge, x + shift, start + i * .016))
    if total:
        y = start + len(rows) * .016
        tokens += [token("총합계", "l", .2, y), token(total, "r", .599 + shift, y)]
    return tokens


def picture(tokens, folder, name="p001.png"):
    import cv2
    im = np.full((HEIGHT, WIDTH), 255, np.uint8)
    for t in tokens:
        x0, y0, x1, y1 = t["box"]
        for x in range(x0, x1, 15):
            im[y0 + 2:y1 - 2, x:min(x + 10, x1)] = 60
    path = Path(folder) / name
    path.write_bytes(cv2.imencode(".png", im)[1].tobytes())
    return str(path)


@contextmanager
def engines(change=None, crops=None):
    """Windows words copied from the printed tokens, with optional misreads."""
    change = change or {}
    source = {}

    def page_init(self, page, real=L.Page.__init__):
        real(self, page)
        source[id(self)] = page

    def page_read(self, rows, scale):
        for row in rows:
            im = self.strip(row)
            words = []
            for t in source[id(self)]["tokens"]:
                x0, y0, x1, y1 = t["box"]
                y = (y0 + y1) / 2 / HEIGHT
                if row["top"] <= y < row["bottom"]:
                    words.append(dict(text=change.get(t["text"], t["text"]), x=x0, y=y0 - int(row["top"] * HEIGHT),
                                      w=x1 - x0, h=y1 - y0))
            row.setdefault("views", []).append((im, words))
        return True
    mode = W._windows_local_mode.set(True)
    try:
        with patch.object(L.Page, "__init__", page_init), patch.object(L.Page, "read", page_read), \
                patch.object(L, "recognise", lambda images: [crops or ("", 0.)] * len(images)), \
                patch.object(A, "_names", lambda pages: None):
            yield
    finally:
        W._windows_local_mode.reset(mode)


def base(issuer="SAMSUNG", **more):
    return dict(dict(issuer=issuer, rows=[], checks=[], errors=[], covered_pages=[], excluded_pages=[],
                     unread_pages=[dict(page=1, reason="x")]), **more)


class ReadingTests(unittest.TestCase):
    def supplement(self, pages, result, **kw):
        with tempfile.TemporaryDirectory() as tmp, engines(**kw):
            doc = dict(pages=[dict(page=i, width=WIDTH, height=HEIGHT, tokens=t, image_path=picture(t, tmp, f"p{i}.png"))
                              for i, t in enumerate(pages, 1)])
            return A.supplement(doc, result)

    def test_a_lost_page_is_read_with_year_total_and_row_proof(self):
        out = self.supplement([samsung_page(total="109,470")], base())
        self.assertEqual([r["merchant"] for r in out["rows"]], [r[2] for r in ROWS])
        self.assertEqual([r["date"] for r in out["rows"]], [f"2026-10-{d}" for d in range(15, 20)])
        self.assertEqual(out["rows"][0]["billed_principal"], 11940)
        self.assertFalse(any(r["field_issues"] for r in out["rows"]))
        self.assertEqual((out["covered_pages"], out["unread_pages"]), ([1], []))
        self.assertEqual(len(out["physical_pages"][0]["row_ids"]), 5)
        self.assertTrue(all(c["ok"] for c in out["checks"]) and out["checks"])

    def test_a_continued_page_without_heading_shares_the_total(self):
        out = self.supplement([samsung_page(), samsung_page([("10.20", "본인001", "가상꽃집", "1,000", "1,000")] * 4,
                                                            total="113,470", shift=.012, heading=False, start=.05)], base())
        self.assertEqual(len(out["rows"]), 9)
        self.assertEqual(out["rows"][-1]["date"], "2026-10-20")
        self.assertEqual([(c["expected"], c["actual"], c["ok"]) for c in out["checks"]], [(113470, 113470, True)])

    def torn(self, drop, base_rows=(), height=.0016, lanes_=5):
        """A statement whose line at drop kept only a strip no engine can read."""
        rows = ROWS[:2] + [("10.17", "본인001", "가상꽃집", "13,000", "13,000")] + ROWS[2:]
        tokens = samsung_page(rows)
        y = .30 + drop * .016
        lost = [t for t in tokens if abs((t["box"][1] + t["box"][3]) / 2 / HEIGHT - y) < .002]
        kept = [t for t in tokens if t not in lost]
        half = int(height * HEIGHT / 2) + 2
        strips = [dict(t, box=[t["box"][0], int(y * HEIGHT) - half, t["box"][2], int(y * HEIGHT) + half])
                  for t in lost if lanes_ == 5 or t["text"] == "10.17"]
        with tempfile.TemporaryDirectory() as tmp, engines():
            doc = dict(pages=[dict(page=1, width=WIDTH, height=HEIGHT, tokens=kept, image_path=picture(kept + strips, tmp))])
            return A.supplement(doc, base(rows=list(base_rows), **(dict(covered_pages=[1], unread_pages=[]) if base_rows else {})))

    def test_a_torn_line_keeps_its_place_as_a_row_to_check(self):
        out = self.torn(2)
        self.assertEqual([r["merchant"] for r in out["rows"]], ["가상상점", "가상약국", None, "가상식당", "가상마트", "가상서점"])
        lost = out["rows"][2]
        self.assertEqual((lost["date"], lost["original_amount"], lost["billed_principal"], lost["note"]), (None, None, None, A.LOST))
        self.assertTrue(all(lost["field_issues"][k] for k in ("date", "merchant", "original_amount", "billed_principal")))
        self.assertEqual(lost["statement_scope"], out["rows"][1]["statement_scope"])
        self.assertTrue(any(A.LOST in e for e in out["errors"]))
        # The page no longer proves that every printed line was read.
        self.assertEqual(out["physical_pages"], [])

    def test_a_gap_without_paid_ink_is_not_a_purchase(self):
        self.assertEqual(len(self.torn(2, lanes_=1)["rows"]), 5)
        self.assertEqual(len(self.supplement([samsung_page()], base())["rows"]), 5)

    def test_a_torn_line_the_parser_already_holds_is_not_added_again(self):
        row = lambda d, m, a: dict(page=1, date=f"2026-10-{d}", merchant=m, original_amount=a, billed_principal=a,
                                   source=f"표 {d}", field_issues={}, confirmed_blank_fields=[])
        full = [row(15, "가상상점", 12000), row(16, "가상약국", 32000), row(17, "가상꽃집", 13000), row(17, "가상식당", 20000),
                row(18, "가상마트", 42000), row(19, "가상서점", 4000)]
        self.assertEqual([r["merchant"] for r in self.torn(2, full)["rows"]], [r["merchant"] for r in full])
        part = self.torn(2, full[:2] + full[3:])["rows"]
        self.assertEqual([r["merchant"] for r in part], ["가상상점", "가상약국", None, "가상식당", "가상마트", "가상서점"])

    def test_a_list_printed_twice_is_totalled_apart_and_marked(self):
        def pages(second, subtotal=True):
            one = lambda v: dict(value=v, ok=True, blank=False)
            row = lambda i, d, a: dict(y=i * .02, cells=dict(date=one(d), merchant=one("가상상점"), original_amount=one(a), billed_principal=one(a)))
            end = lambda i, text, **k: dict(y=i * .02, summary=True, text=text, cells=dict(billed_principal=one(21000)), **k)
            first = [(f"07{d:02}", d * 1000) for d in range(1, 7)]
            top = [row(i, *v) for i, v in enumerate(first)] + [end(6, "일시불소계 6건")] * subtotal + [row(i, *v) for i, v in enumerate(second[:2], 7)]
            rest = [row(i, *v) for i, v in enumerate(second[2:])] + [end(9, "총합계 6건", total=True)]
            heading = types.SimpleNamespace(tokens=[])
            return first, {1: (heading, [dict(rows=top, fit=(0, "compact"))]), 2: (heading, [dict(rows=rest, fit=(0, "compact"))])}

        def judged(second=None, **k):
            first, _ = pages([])
            _, made = pages(second or first, **k)
            with patch.object(A, "window_of", side_effect=[("a", "b"), None]):
                A._groups(made, "HYUNDAI", "HYUNDAI")
            return [r for _, found in made.values() for r in found[0]["rows"] if not r.get("summary")]
        rows = judged()
        self.assertEqual([r.get("copy") for r in rows], [None] * 6 + [(1, 1)] * 6)
        self.assertEqual([r["scope"][-1] for r in rows], ["1"] * 6 + ["2"] * 6)
        self.assertEqual({A._statement(r)[-1] for r in rows}, {"1"})
        self.assertEqual({r["window"] for r in rows}, {("a", "b")})
        self.assertTrue(all(r["control"]["sum"] == 21000 for r in rows))
        # One misread amount is still the same list, other purchases are not.
        self.assertTrue(judged([("0701", 7000)] + [(f"07{d:02}", d * 1000) for d in range(2, 7)])[-1].get("copy"))
        self.assertFalse(any(r.get("copy") for r in judged([(f"07{d:02}", d * 1100) for d in range(1, 7)])))
        self.assertFalse(any(r.get("copy") for r in judged(subtotal=False)))

    def test_purchases_added_from_the_copy_join_the_copy(self):
        def cells(d, a):
            one = lambda v: dict(value=v, text=str(v), ok=True, blank=False, seen=set(), had=True)
            return dict(date=one(d), merchant=one("가상상점"), original_amount=one(a), billed_principal=one(a))
        items = [dict(y=.1 + i * .02, top=.09 + i * .02, bottom=.11 + i * .02, dated=True, lanes={}, page=1, window=("2026-07-01", "2026-07-31"),
                      scope=f"HYUNDAI:lane:{1 + (i > 5)}", cells=cells(f"07{i % 6 + 1:02}", (i % 6 + 1) * 1000)) for i in range(12)]
        for r in items[6:]:
            r.update(copy=(1, 1), twin=items[0])
        old = [dict(page=1, date=f"2026-07-{i + 1:02}", merchant="가상상점", original_amount=(i + 1) * 1000, billed_principal=(i + 1) * 1000,
                    source=f"표 {i}", statement_scope="s", field_issues={}, confirmed_blank_fields=[]) for i in range(6)]
        result = base("HYUNDAI", rows=old)
        with patch.object(A, "proven", lambda *a: True), patch.object(A, "lost_rows", lambda *a: []), \
                patch.object(A, "to_row", lambda r, n, i, k, w, s: dict(old[0], date=f"2026-{r['cells']['date']['value'][:2]}-{r['cells']['date']['value'][2:]}",
                    original_amount=r["cells"]["original_amount"]["value"], billed_principal=r["cells"]["billed_principal"]["value"],
                    source=f"{r['y']}", statement_scope=s, field_issues={}, note=None)), \
                patch.object(A, "overlay", lambda *a: None), \
                patch.object(A, "align", lambda a, b: [*zip(a, b), *((None, r) for r in b[6:])]):
            A._merge({}, result, {1: (None, [dict(rows=items, region={})])}, "HYUNDAI", "HYUNDAI", set())
        self.assertEqual([r["statement_scope"][-1] for r in result["rows"]], ["1"] * 6 + ["2"] * 6)
        self.assertEqual([A.COPY in (r.get("note") or "") for r in result["rows"]], [False] * 6 + [True] * 6)

    def test_the_period_bounds_the_last_worn_date(self):
        from datetime import date
        def last(window, day="0607"):
            one = lambda v: dict(value=v, ok=True, blank=False)
            rows = [dict(worn=True, window=window, cells=dict(date=one(d), original_amount=one(1), billed_principal=one(1))) for d in ("0605", day)]
            A._wear(rows, True)
            return rows[1]["cells"]["date"]["ok"]
        self.assertTrue(last((date(2026, 4, 1), date(2026, 6, 30))))
        self.assertFalse(last((date(2026, 4, 1), date(2026, 8, 31))))
        self.assertFalse(last((date(2026, 4, 1), date(2026, 6, 30)), "0616"))
        self.assertFalse(last(None))

    def test_a_name_only_one_engine_reads_stays_flagged(self):
        out = self.supplement([samsung_page()], base(), change={"가상약국": "가상악국"})
        self.assertIn("merchant", out["rows"][1]["field_issues"])
        self.assertNotIn("merchant", out["rows"][0]["field_issues"])

    def test_an_amount_contradicted_by_windows_stays_flagged(self):
        out = self.supplement([samsung_page()], base(), change={"19,900": "19,500"})
        self.assertIn("billed_principal", out["rows"][2]["field_issues"])

    def test_wrong_printed_total_is_reported(self):
        out = self.supplement([samsung_page(total="99,999")], base())
        self.assertFalse(out["checks"][0]["ok"])
        self.assertTrue(any("불일치" in e for e in out["errors"]))

    def test_existing_rows_are_filled_or_contradicted_and_missed_rows_added(self):
        def old(k, **more):
            d, _, name, a, b = ROWS[k]
            return dict(dict(page=1, date="2026-" + d.replace(".", "-"), merchant=name, original_amount=int(a.replace(",", "")),
                             billed_principal=int(b.replace(",", "")), fee=None, field_issues={},
                             confirmed_blank_fields=["fee"], statement_scope="s"), **more)
        rows = [old(0, merchant="가상상접"), old(1, merchant=None, field_issues={"merchant": ["x"]}),
                old(2, original_amount=20300), old(4, fee=1, confirmed_blank_fields=[])]
        out = self.supplement([samsung_page()], base(rows=rows, covered_pages=[1], unread_pages=[]))
        self.assertEqual(len(out["rows"]), 5)
        self.assertTrue(out["rows"][0]["field_issues"]["merchant"])
        self.assertEqual((out["rows"][1]["merchant"], out["rows"][1]["field_issues"]), ("가상약국", {}))
        self.assertTrue(out["rows"][2]["field_issues"]["original_amount"])
        self.assertEqual((out["rows"][3]["merchant"], out["rows"][3]["statement_scope"]), ("가상마트", "s"))
        self.assertIsNone(out["rows"][4]["fee"])

    def test_nothing_changes_without_windows_mode(self):
        result = base()
        with tempfile.TemporaryDirectory() as tmp:
            t = samsung_page()
            doc = dict(pages=[dict(page=1, width=WIDTH, height=HEIGHT, tokens=t, image_path=picture(t, tmp))])
            self.assertEqual(A.supplement(doc, result)["rows"], [])


class CorporateTests(unittest.TestCase):
    def test_three_line_rows_card_subtotal_and_a_row_cut_by_the_page_end(self):
        t = [token("이용대금명세서|신한카드법인", "l", .5, .04, .004), token("가맹점명/", "l", .42, .08)]

        def add(y, text, edge, x):
            t.append(token(text, edge, x, y))
        bills = [("가상식당", "41,000원", "0원", "41,000원"), ("가상서점", "12,340원", "0원", "12,340원"),
                 ("GASANG AIR", "20,050원", "50원", "20,000원"), ("가상주유소", "50,000원", "0원", "50,000원")]
        for i, (name, gross, fee, net) in enumerate(bills):
            y = .12 + i * .037
            for dy, text, edge, x in ((-.0105, "1234-56**-****-7890", "l", .115), (-.0105, name, "l", .40), (-.0105, "00/00", "l", .687),
                                      (-.0105, fee, "r", .898), (0, f"2026.05.{11 + i}.", "l", .233), (0, f"9000001{i}", "l", .315),
                                      (0, "1112223334", "l", .413), (0, gross, "r", .6615), (.0105, "0원", "r", .74), (.0105, net, "r", .898)):
                add(y + dy, text, edge, x)
        y = .12 + 4 * .037
        for text, edge, x in (("1234-56**-****-7890", "l", .115), ("2026.05.30.", "l", .233), ("90000019", "l", .315),
                              ("가상약국", "l", .40), ("9,000원", "r", .6615), ("00/00", "l", .687), ("0원", "r", .898)):
            add(y, text, edge, x)
        add(y + .03, "카드소계", "l", .328)
        add(y + .03, "5건/132,390원", "r", .90)
        with tempfile.TemporaryDirectory() as tmp, engines():
            doc = dict(pages=[dict(page=1, width=WIDTH, height=HEIGHT, tokens=t, image_path=picture(t, tmp))])
            out = A.supplement(doc, base("SHINHAN"))
        self.assertEqual([r["merchant"] for r in out["rows"]], [b[0] for b in bills] + ["가상약국"])
        self.assertEqual((out["rows"][2]["original_amount"], out["rows"][2]["fee"], out["rows"][2]["billed_principal"]), (20050, 50, 20000))
        self.assertEqual(out["rows"][4]["date"], "2026-05-30")
        self.assertEqual([(c["expected"], c["actual"]) for c in out["checks"]], [(132390, 132390), (5, 5)])


def reading(text, count=6, **more):
    return N.Evidence(**dict(dict(text=text, count=count, printed=text, rival=.01, near=.01, vowel=0., sure=.95,
                                  votes={text: count}, latin=None), **more))


class NameTests(unittest.TestCase):
    def judge(self, *items):
        cells = [dict(dict(ok=False, value=None, text="", windows=[], worn=False, names=None), **c) for c in items]
        N.judge(cells)
        return [(c["ok"], c["value"]) for c in cells]

    def test_two_engines_and_steady_renderings_confirm(self):
        name = "가상상점"
        self.assertEqual(self.judge(dict(names=reading(name, 4), windows=[name])), [(True, name)])
        self.assertFalse(self.judge(dict(names=reading(name, 3), windows=[name]))[0][0])
        self.assertTrue(self.judge(dict(names=reading(name), windows=["가상상즘"]))[0][0])
        self.assertFalse(self.judge(dict(names=reading(name, rival=.2), windows=["가상상즘"]))[0][0])
        self.assertFalse(self.judge(dict(names=reading(name), windows=["무관"]))[0][0])

    def test_equal_misreads_of_both_engines_are_not_enough(self):
        name = "가상밥상"
        before = dict(ok=True, value=name, windows=[name])
        self.assertTrue(self.judge(dict(before, names=reading(name)))[0][0])
        for weak in (dict(near=.3), dict(vowel=.2), dict(sure=.3)):
            self.assertFalse(self.judge(dict(before, names=reading(name, **weak)))[0][0])
        self.assertFalse(self.judge(dict(before, names=reading("가성밥상", 4)))[0][0])
        self.assertFalse(self.judge(before)[0][0])

    def test_a_clear_lead_over_every_other_reading_confirms_a_doubted_name(self):
        name, sure = "가상밥상", lambda c: self.judge(c, *[dict(names=reading(n), windows=[n]) for n in ("나무", "바다")])[0]
        doubted = lambda lead, windows=(name,), count=6, **more: dict(
            names=reading(name, count, near=.3, lead=lead, **more), windows=list(windows))
        self.assertEqual(sure(doubted((1.2, -.5))), (True, name))
        self.assertEqual(sure(doubted((1.2, -.5), count=3)), (True, name))
        # The other engine must repeat it, or every rendering must put it far ahead.
        far = ("가상밤상",)
        self.assertEqual(sure(doubted((3.2, 2.1), far)), (True, name))
        for weak in (doubted((.9, .5)), doubted(None), doubted((2.9, 2.1), far), doubted((3.2, 1.9), far),
                     doubted((3.2, 2.1), far, 5), doubted((3.2, 2.1), ("무관",)), doubted((9., 9.), won=.1),
                     doubted((9., 9.), (name, "가상밥상점")), doubted((9., 9.), ("가상밥",))):
            self.assertFalse(sure(weak)[0], weak)
        worn = dict(names=reading("가상서을", near=.3, lead=(9., 9.)), windows=["가상서을"], worn=True)
        self.assertFalse(sure(worn)[0])

    def test_a_lead_means_nothing_in_an_unsteady_file_or_beside_a_twin(self):
        clear = dict(names=reading("가상밥상", near=.3, lead=(9., 9.)), windows=["가상밥상"])
        blurred = [dict(names=reading(n, 2), windows=[]) for n in ("나무", "바다", "하늘")]
        self.assertFalse(self.judge(clear, *blurred)[0][0])
        twin = dict(names=reading("가상밤상", near=.3, lead=(9., 9.)), windows=["가상밤상"])
        self.assertEqual([ok for ok, _ in self.judge(clear, twin)], [False, False])

    def test_a_capital_dropped_between_syllables_is_taken_from_the_other_engine(self):
        short = lambda *windows: dict(names=reading("가상포인트", near=.3, lead=(-1., -2.)), windows=list(windows))
        self.assertEqual(self.judge(short("가상M포인트", "가싱M포인트"))[0], (True, "가상M포인트"))
        for other in ("3가상포인트", "가상포인트M", "가상1포인트", "가상I포인트", "가상MK포인트"):
            self.assertFalse(self.judge(short(other))[0][0], other)

    def test_latin_hooks_confused_by_the_first_model_come_from_the_second(self):
        code = lambda text, *latin: dict(names=reading(text, 3, latin=latin))
        self.assertEqual(self.judge(code("ABCAJ*CHAT", "ABCAI *CHAT", "ABCAI *CHAT"))[0], (True, "ABCAI*CHAT"))
        self.assertFalse(self.judge(code("SHOP,KAI:20", "SHOP,KAW:20", "SHOP,KAW:20"))[0][0])
        self.assertFalse(self.judge(code("ABCAJ*CHAT", "ABCAI *CHAT", "ABCAJ *CHAT"))[0][0])

    def test_lead_is_the_log_likelihood_gap_to_the_best_rival(self):
        import math
        import numpy as np
        chars = ["", "가", "나", "다", " "]
        row = lambda **p: [p.get(k, .0001) for k in ("blank", "a", "b", "c", "space")]
        frames = np.array([row(a=.9), row(a=.9), row(space=.9), row(b=.6, c=.3), row(blank=.9)])
        found = N._likelihoods(np.c_[frames[:, 0] + frames[:, 4], frames[:, 1:4], frames[:, 4] * 0],
                               chars, ["가나", "가다", "가가", "없"])
        self.assertAlmostEqual(found[0], math.log(.9 * .9 * .9001 * .6 * .9001), 3)
        self.assertAlmostEqual(found[0] - found[1], math.log(2), 6)
        self.assertLess(found[2], found[1])
        self.assertEqual(found[3], -np.inf)
        median, least = N._lead([frames, frames], chars, "가나", {"가나"})
        self.assertAlmostEqual(median, math.log(2), 6)
        self.assertAlmostEqual(least, math.log(2), 6)

    def test_printed_marks_before_a_name_are_not_part_of_it(self):
        self.assertEqual(N.tidy("③가상상점"), "가상상점")
        e = N.summarise([[(c, .9, {}) for c in "③가상 상점"]] * 6)
        self.assertEqual((e.text, e.printed), ("가상상점", "가상 상점"))

    def test_one_letter_twins_doubt_each_other_unless_one_dominates(self):
        a, b = (dict(names=reading(n), windows=[n]) for n in ("가상홍점", "가상흥점"))
        self.assertEqual([ok for ok, _ in self.judge(a, a, b)], [False] * 3)
        self.assertEqual([ok for ok, _ in self.judge(*[a] * 6, b)], [True] * 6 + [False])

    def test_a_clean_name_supports_its_fainter_repeats(self):
        clean = dict(names=reading("가상서점"), windows=["가상서점"])
        faint = dict(names=reading("가상서점", 3, near=.4), windows=[])
        self.assertEqual([ok for ok, _ in self.judge(clean, faint)], [True, True])
        self.assertEqual([ok for ok, _ in self.judge(faint)], [False])

    def test_worn_syllables_and_lone_fax_readings_stay_flagged(self):
        fax = lambda name, **k: dict(names=reading(name), windows=[name], worn=True, **k)
        self.assertEqual([ok for ok, _ in self.judge(fax("서을상점"), fax("가상약국"))], [False, True])
        self.assertFalse(self.judge(dict(names=reading("가상약국"), windows=["가상악국"], worn=True))[0][0])

    def test_latin_names_need_the_latin_model(self):
        name = "GASANG AI"
        cut = "GASANGA"
        votes = {cut: 4, "GASANGAI": 2}
        self.assertEqual(self.judge(dict(ok=True, value=cut, names=reading(cut, 4, votes=votes, latin=(name, name)))), [(True, "GASANGAI")])
        for latin in (None, ("", ""), ("OTHER", "OTHER"), (name, name)):
            self.assertFalse(self.judge(dict(ok=True, value=cut, names=reading(cut, latin=latin)))[0][0])
        self.assertEqual(self.judge(dict(names=reading("GASHOP", latin=("GA SHOP", "GASH0P")))), [(True, "GASHOP")])

    def test_one_and_capital_i_in_a_code_stay_flagged(self):
        for name, ok in (("GASANG*7A7B78123", False), ("GASANG*7A7B78823", True), ("GASANGAI", True)):
            self.assertEqual(self.judge(dict(names=reading(name, latin=(name, name))))[0][0], ok)

    def test_evidence_counts_look_alikes_and_repairs_edge_marks(self):
        one = lambda text, **other: [(c, .9, other if c == "홍" else {}) for c in text]
        e = N.summarise([one("가홍점", 흥=.3)] * 4 + [one(";가홍점")] * 2)
        self.assertEqual((e.text, e.count, round(e.rival, 1), round(e.near, 1)), ("가홍점", 6, .3, .3))
        self.assertEqual(N.tidy("{주)가상"), "(주)가상")
        self.assertTrue(N.twins("가홍점", "가흥점"))
        self.assertFalse(N.twins("가홍점", "가강점"))


class RuleTests(unittest.TestCase):
    def test_year_follows_the_window_and_the_installment_round(self):
        w = date(2026, 12, 14), date(2027, 1, 13)
        self.assertEqual(L.dated("1230", w), date(2026, 12, 30))
        self.assertEqual(L.dated("0105", w), date(2027, 1, 5))
        self.assertEqual(L.dated("1020", w, 3), date(2026, 10, 20))
        self.assertIsNone(L.dated("0610", w))
        self.assertIsNone(L.dated("0105", None))

    def test_cash_advance_window_is_not_the_purchase_window(self):
        def tok(text):
            return [dict(t=text, s=1., x0=.05, x1=.9, x=.4, y=.1, y0=.097, y1=.103)]
        both = "이용기간:[일시불/할부]2026.07.14~2026.08.13[단기카드대출(현금서비스)]2026.06.29~2026.07.28"
        self.assertEqual(L.period(tok(both)), (date(2026, 7, 14), date(2026, 8, 13)))
        self.assertIsNone(L.period(tok("단기카드대출(현금서비스)이용기간:2026.06.29~2026.07.28")))

    def test_hyundai_closing_date_bounds_the_window(self):
        def tok(text, y):
            return dict(t=text, s=1., x0=.05, x1=.3, x=.2, y=y, y0=y, y1=y)
        found = A.window_of([tok("결제일:2027년01월15일", .1), tok("작성기준일:01월04일", .12)], "HYUNDAI")
        self.assertEqual(found[1], date(2027, 1, 4))
        self.assertEqual(L.dated("1220", found), date(2026, 12, 20))

    def test_a_near_twin_of_a_common_name_is_not_confirmed(self):
        def row(name):
            return dict(cells=dict(merchant=dict(value=name, ok=True)))
        rows = [row("가상팡"), row("가상팡"), row("가상광"), row("가상점1호"), row("가상점2호"), row("가상점2호")]
        A._confusable(rows)
        self.assertEqual([r["cells"]["merchant"]["ok"] for r in rows], [True, True, False, True, True, True])

    def test_look_alike_vowels_need_undisputed_reads(self):
        def judge(reads, views):
            page = SimpleNamespace(windows=lambda row, field, whole=False: views)
            row = dict(cells=dict(merchant=dict(reads=[(t, t, .99) for t in reads], ok=False, score=0.)))
            L._settle(page, row, "merchant")
            return row["cells"]["merchant"]["ok"]
        self.assertFalse(judge(["가상엔상점"], ["가상엔상점"]))
        self.assertTrue(judge(["가상엔상점", "가상엔상점"], ["가상엔상점"]))
        self.assertFalse(judge(["가상엔상점", "가상앤상점"], ["가상엔상점"]))
        self.assertTrue(judge(["가상상점"], ["가상상점"]))

    def test_a_date_one_digit_out_of_order_is_distrusted(self):
        def row(md):
            return dict(cells=dict(date=dict(value=md, ok=True), installment=dict(blank=True)))
        rows = [row(v) for v in ("0812", "0812", "0613", "0813", "0401", "0814")]
        A._misplaced(rows)
        self.assertEqual([r["cells"]["date"]["ok"] for r in rows], [True, True, False, True, True, True])

    def test_the_same_statement_scanned_twice_keeps_two_totals(self):
        def page(number, amounts):
            one = lambda v: dict(value=v, ok=True, blank=False)
            rows = [dict(y=.1 + i * .02, cells=dict(date=one("0701"), merchant=one("가상상점"), original_amount=one(a), billed_principal=one(a)))
                    for i, a in enumerate(amounts)]
            rows.append(dict(y=.5, total=True, summary=True, text="총합계 3건", cells=dict(billed_principal=one(6000))))
            return number, (types.SimpleNamespace(tokens=[]), [dict(rows=rows, fit=(0, "compact"))])
        scopes = lambda *p: [[r["scope"] for r in v["rows"] if "scope" in r] for _, found in p for v in found[1]]
        twice = [page(1, (1000, 2000, 3500)), page(2, (1000, 2000, 3500))]
        A._groups(dict(twice), "HYUNDAI", "HYUNDAI")
        self.assertNotEqual(*[s[0] for s in scopes(*twice)])
        footers = [page(1, (1000,)), page(2, (2000, 3000))]
        A._groups(dict(footers), "NH", "NH")
        self.assertEqual(*[s[0] for s in scopes(*footers)])
        tail = [dict(t="총 합계1 건", x0=.27, x1=.39, y=.1), dict(t="0", x0=.45, x1=.46, y=.1), dict(t="4,000", x0=.68, x1=.77, y=.1)]
        first, last = page(1, (4000,)), page(3, (6000,))
        first[1][1][0]["rows"].pop()
        A._groups({1: first[1], 2: (types.SimpleNamespace(tokens=tail), []), 3: last[1]}, "HYUNDAI", "HYUNDAI")
        self.assertEqual(first[1][1][0]["rows"][0]["control"]["sum"], 4000)
        self.assertNotEqual(*[s[0] for s in scopes(first, last)])

    def test_a_january_statement_gives_december_the_year_before(self):
        def item(page, md, scope, round_=None, window=None):
            c = lambda v: dict(value=v, text=v, ok=v is not None, blank=v is None, seen=set())
            return dict(page=page, y=.1, scope=scope, window=window, cells=dict(
                date=c(md), installment=c(f"3/{round_}" if round_ else None), merchant=c("가상상점"), billed_principal=c(1000)))
        attest = lambda start, month, year=None: dict(start_page=start, statement_month=month, transaction_year=year, attestation=True)

        def dates(items, *segments):
            pages = {}
            for r in items:
                pages.setdefault(r["page"], (None, [dict(rows=[])]))[1][0]["rows"].append(r)
            A._attested(pages, list(segments))
            return [A.to_row(r, r["page"], "HYUNDAI", "HYUNDAI", r["window"], r["scope"]) for r in items]
        first = lambda: [item(1, "1203", "a"), item(1, "1231", "a"), item(2, "0105", "a"), item(2, "1105", "a", 2), item(2, "0620", "a")]
        rows = dates(first() + [item(3, "0110", "b")], attest(1, "2027-01"))
        self.assertEqual([r["date"] for r in rows], ["2026-12-03", "2026-12-31", "2027-01-05", "11-05", "06-20", "01-10"])
        self.assertEqual([(r.get("date_source"), r.get("source_date"), r.get("segment_start_page")) for r in rows[1:3]],
                         [("user", "12-31", 1), ("user", "01-05", 1)])
        self.assertEqual(["date" in r["field_issues"] for r in rows], [False] * 3 + [True] * 3)
        rows = dates(first()[:3] + [item(3, "0110", "b"), item(3, "0210", "b")], attest(1, "2027-01"), attest(3, "2027-02"))
        self.assertEqual([r["date"] for r in rows[2:]], ["2027-01-05", "2027-01-10", "2027-02-10"])
        rows = dates(first()[:3], attest(1, "2027-01", 2026))
        self.assertEqual([r["date"] for r in rows], ["2026-12-03", "2026-12-31", "01-05"])
        printed = (date(2025, 12, 1), date(2026, 1, 31))
        rows = dates([item(1, "1203", "a", window=printed)], attest(1, "2027-01"))
        self.assertEqual((rows[0]["date"], rows[0]["date_source"]), ("2025-12-03", "printed"))

    def test_a_yearless_statement_is_dated_by_its_scan_day(self):
        c = lambda v: dict(value=v, text=v, ok=v is not None, blank=v is None, seen=set())

        def dates(days, scan, **more):
            items = [dict(dict(page=1, y=.1, scope="a", window=None, cells=dict(
                date=c(v[:4]), installment=c(v[5:] or None), merchant=c("가상상점"), billed_principal=c(1000))), **more) for v in days]
            A._scanned({1: (None, [dict(rows=items)])}, scan)
            return [A.to_row(r, 1, "HYUNDAI", "HYUNDAI", r["window"], "a") for r in items]
        january = ["1203", "1231", "0105", "1105 3/2"]
        for scan, year in ((date(2027, 1, 20), 2027), (date(2027, 12, 20), 2027), (date(2028, 1, 4), 2027)):
            rows = dates(january, scan)
            self.assertEqual([r["date"] for r in rows], [f"{year - 1}-12-03", f"{year - 1}-12-31", f"{year}-01-05", "11-05"])
            self.assertEqual([r.get("date_source") for r in rows], ["scan"] * 3 + [None])
            self.assertEqual(rows[1]["source_date"], "12-31")
        self.assertEqual([r["date"] for r in dates(["0227", "0229", "0301"], date(2028, 3, 9))], ["2028-02-27", "2028-02-29", "2028-03-01"])
        answered = dates(january, date(2028, 1, 20), attested=dict(start_page=1, statement_month="2026-01", transaction_year=None))
        self.assertEqual([(r["date"], r.get("date_source")) for r in answered[1:3]], [("2025-12-31", "user"), ("2026-01-05", "user")])
        for days in (["1203", "1231"], ["0105", "0610", "1203"]):
            self.assertTrue(all(r["field_issues"]["date"] for r in dates(days, date(2027, 1, 20))))
        printed = dates(["1203"] * 3, date(2027, 1, 20), window=(date(2024, 12, 1), date(2024, 12, 31)))
        self.assertEqual({(r["date"], r["date_source"]) for r in printed}, {("2024-12-03", "printed")})

    def test_the_user_answer_dates_a_yearless_statement_before_the_scan_day(self):
        c = lambda v: dict(value=v, text=v, ok=v is not None, blank=v is None, seen=set())

        def run(scan, answers):
            pages, items, asked, told = {}, [], [], []
            for page, scope, days in ((1, "a", ("1203", "1231")), (2, "a", ("0105",)), (3, "b", ("0106", "0120", "0130"))):
                rows = [dict(page=page, y=.1, scope=scope, window=None, cells=dict(
                    date=c(v), installment=c(None), merchant=c("가상상점"), billed_principal=c(1000))) for v in days]
                pages[page] = (None, [dict(rows=rows)])
                items += rows
            used = A._scanned(pages, scan, lambda q: asked.extend(q) or answers, told)
            rows = [A.to_row(r, r["page"], "HYUNDAI", "HYUNDAI", r["window"], r["scope"]) for r in items]
            return used, asked, told, [(r["date"], r.get("date_source")) for r in rows]
        used, asked, told, rows = run(date(2028, 2, 9), [2026, None])
        self.assertEqual([(q["pages"], q["first"], q["last"], q["auto"], q["years"][:2]) for q in asked],
                         [([1, 2], "12-03", "01-05", 2028, [2028, 2027]), ([3, 3], "01-06", "01-30", 2028, [2028, 2027])])
        self.assertEqual(told, [dict(start_page=1, statement_month="2026-01", transaction_year=None, attestation=True)])
        self.assertEqual(rows, [("2025-12-03", "user"), ("2025-12-31", "user"), ("2026-01-05", "user"),
                                ("2028-01-06", "scan"), ("2028-01-20", "scan"), ("2028-01-30", "scan")])
        for silence in ([], None, [None, None], [1900, "2026"]):
            used, _, told, rows = run(date(2028, 2, 9), silence)
            self.assertEqual((used, told, rows[1], rows[2]), (True, [], ("2027-12-31", "scan"), ("2028-01-05", "scan")))
        used, asked, told, rows = run(None, [None, date.today().year - 1])
        self.assertEqual((used, asked[0]["auto"], rows[0][0]), (False, None, "12-03"))
        self.assertEqual(rows[3], (f"{date.today().year - 1}-01-06", "user"))

    def test_hyundai_count_skips_refunds_and_zero_lines(self):
        row = lambda used, paid, fee=0: dict(original_amount=used, billed_principal=paid, fee=fee)
        rows = [row(5000, 5000), row(5800, 0), row(-5800, 0), row(0, 0), row(0, 0, 2000),
                dict(original_amount=None, billed_principal=None, fee=None, merchant="가상 포인트 사용")]
        got = lambda scope: [c["actual"] for c in A._checks(rows, dict(sum=5000, count=3), "합계", scope)]
        self.assertEqual(got("HYUNDAI:lane:1"), [None, 3])
        self.assertEqual(got("NH:lane:1"), [None, 6])

    def test_worn_fax_digits_need_the_printed_sum(self):
        def rows():
            def row(md, name, amount):
                one = lambda v: dict(value=v, ok=True, blank=False)
                return dict(worn=True, cells=dict(date=one(md), merchant=one(name), original_amount=one(amount), billed_principal=one(amount)))
            return [row("0701", "가상상점", 2100), row("0716", "가상병원", 2580), row("0718", "서을상점", 3000), row("0720", "가상약국", 4000)]
        loose, summed = rows(), rows()
        A._wear(loose, False)
        A._wear(summed, True)
        state = lambda rs, f: [r["cells"][f]["ok"] for r in rs]
        self.assertEqual(state(loose, "billed_principal"), [True, False, True, True])
        self.assertEqual(state(summed, "billed_principal"), [True] * 4)
        self.assertEqual(state(loose, "date"), [True, False, False, True])

    def test_a_parser_name_refuted_by_the_image_is_flagged(self):
        cell = lambda text, count, twin=False: dict(names=reading(text, count), twin=twin)
        for name, count, twin, trusted in (("가성밥상", 5, False, True), ("가상밥상", 6, True, True),
                                           ("가성밥상", 3, False, False), ("가상밥상", 6, False, False),
                                           ("전혀다른이름", 6, False, False)):
            self.assertEqual(A._refuted("가상밥상", cell(name, count, twin), True), trusted)
            self.assertEqual(A._refuted("가상밥상", cell(name, count, twin), False), trusted or name != "가상밥상")

    def test_installment_arithmetic_exposes_a_misread(self):
        def row(total, paid, n=3, k=3, fee=0):
            return dict(original_amount=total, billed_principal=paid, installment_months=n, installment_round=k, fee=fee)
        rows = [row(300300, 100100), row(300600, 100100), row(100000, 33400, k=1), row(5000, 5000, None, None, 1)]
        A.audit(rows)
        self.assertEqual([sorted(r["field_issues"]) for r in rows],
                         [[], ["billed_principal", "original_amount"], [], ["fee"]])

    def test_numbers_and_installments(self):
        self.assertEqual(L.normalise("gross", "9,500원"), 9500)
        self.assertEqual(L.normalise("installment", "3/2"), "3/2")
        self.assertEqual(L.normalise("card", "1234-56**_*****7890"), L.normalise("card", "1234-56*****7890"))
        self.assertIsNone(L.normalise("installment", "2/3"))
        self.assertIsNone(L.normalise("installment", ":"))
        self.assertEqual(L.normalise("installment", "00/00"), "0/0")
        self.assertIsNone(L.digits("13.40"))

    def test_corporate_statement_is_shinhan(self):
        words = ["이용대금명세서|신한카드법인", "당월거래내역", "입금회차/", "현지사용액"]
        page = dict(page=1, width=1000, height=1000, tokens=[dict(text=t, score=1., box=[10, 10 + i * 20, 200, 25 + i * 20])
                                                             for i, t in enumerate(words)])
        self.assertEqual(dispatch.identify(dict(pages=[page]))[0], "SHINHAN")
        self.assertTrue(A.corporate(dict(pages=[page])))


if __name__ == "__main__":
    unittest.main()
