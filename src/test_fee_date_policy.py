"""Synthetic-only tests for the owner's stated date policy."""
import unittest
from copy import deepcopy
from fee_date_policy import apply_blank_adjustment_dates,POLICY_END,POLICY_MAX
def fee(**kw):
    x=dict(date=None,date_blank_eligible=True,date_blank_verified=True,date_blank_evidence="explicit_ancillary_section_visible_blank",type="연회비",statement_scope="synthetic-statement",statement_month="2032-01",card="가상0001")
    x.update(kw);return x
def tx(d,**kw):
    x=dict(date=d,date_source="printed",date_role="usage",statement_scope="synthetic-statement",statement_month="2032-01",card="가상0001",type="일시불")
    x.update(kw);return x
def evaluate(*rows):return apply_blank_adjustment_dates({"rows":list(rows),"errors":[]})
class PolicyTests(unittest.TestCase):
    def test_end_precedes_latest(self):
        v=fee(period_end="2031-12-31",period_end_source="printed_installment_window",card=None)
        r=evaluate(v,tx("2031-12-20"));self.assertFalse(r["errors"]);self.assertEqual(v["date"],"2031-12-31");self.assertEqual(v["date_source"],POLICY_END)
    def test_latest_exact_scope_card(self):
        v=fee()
        r=evaluate(v,tx("2032-01-05"),tx("2032-01-07"),tx("2032-01-30",card="가상0002"),tx("2032-01-25",statement_scope="other"),tx("2032-02-01",statement_month="2032-02"),tx("2032-01-20",date_role="payment"),tx("2032-01-19",date_source="user"))
        self.assertFalse(r["errors"]);self.assertEqual(v["date"],"2032-01-07");self.assertEqual(v["date_source"],POLICY_MAX)
    def test_unknown_scope_or_card_blocks(self):
        for v,others in [(fee(statement_scope=None),[tx("2032-01-01")]),(fee(card=None),[tx("2032-01-01")]),(fee(),[tx("2032-01-01",card="other")])]:
            self.assertTrue(evaluate(v,*others)["errors"]);self.assertIsNone(v["date"])
    def test_single_card_proof_only(self):
        v=fee(card=None,statement_card_verified=True);r=evaluate(v,tx("2032-01-03",statement_card_verified=True));self.assertFalse(r["errors"]);self.assertEqual(v["date"],"2032-01-03")
        v=fee(card=None,statement_card_verified=True);r=evaluate(v,tx("2032-01-03",statement_card_verified=True),tx("2032-01-04",card="가상0002",statement_card_verified=True));self.assertTrue(r["errors"])
    def test_ocr_missing_ordinary_never_fill(self):
        v=fee(date_blank_eligible=False,date_blank_verified=False,type="일시불");evaluate(v,tx("2032-01-03"));self.assertIsNone(v["date"])
    def test_printed_preserved(self):
        v=fee(date="2032-01-01",date_blank_eligible=False,date_source="printed");evaluate(v,tx("2032-01-03"));self.assertEqual(v["date"],"2032-01-01")
    def test_original_date_counterevidence_preserved(self):
        for evidence in ({"original_date":"2032-01-03"},
                         {"date_source":"printed"},
                         {"original_date":7}):
            v=fee(**evidence,period_end="2032-01-31",
                  period_end_source="printed_installment_window")
            r=evaluate(v)
            self.assertTrue(r["errors"])
            self.assertIsNone(v["date"])
            self.assertEqual(r["policy_date_rows"],0)
            for k,value in evidence.items():self.assertEqual(v[k],value)
    def test_missing_blank_evidence_blocks(self):
        v=fee(date_blank_evidence=None);self.assertTrue(evaluate(v,tx("2032-01-03"))["errors"]);self.assertIsNone(v["date"])
    def test_native_blank_unverified(self):
        v=fee(date_blank_verified=False,period_end="2032-01-31",period_end_source="printed_installment_window");self.assertTrue(evaluate(v)["errors"]);self.assertIsNone(v["date"])
    def test_bad_period_never_fallback(self):
        v=fee(period_end="2032-02-30",period_end_source="printed_installment_window");self.assertTrue(evaluate(v,tx("2032-01-03"))["errors"]);self.assertIsNone(v["date"])
        v=fee(period_end="2032-01-31",period_end_source="printed_installment_window");self.assertTrue(evaluate(v,tx("2032-01-03",period_end="2032-01-29",period_end_source="printed_installment_window"))["errors"])
    def test_no_dates(self):
        v=fee();self.assertTrue(evaluate(v)["errors"]);self.assertIsNone(v["date"])
    def test_explicit_fee_kind_required(self):
        v=fee(type="일시불");self.assertTrue(evaluate(v,tx("2032-01-03"))["errors"]);self.assertIsNone(v["date"])
    def test_idempotent_revalidation(self):
        v=fee();r=evaluate(v,tx("2032-01-03"));self.assertEqual(v["date"],"2032-01-03")
        self.assertFalse(apply_blank_adjustment_dates(r)["errors"])
        self.assertEqual(r["policy_date_rows"],1)
    def test_prior_policy_date_not_source(self):
        v=fee();w=fee(date="2032-01-31",date_source=POLICY_END,date_blank_eligible=False)
        r=evaluate(v,tx("2032-01-02"),w);self.assertEqual(v["date"],"2032-01-02")
    def test_optional_month_same_scope_and_period(self):
        v=fee(statement_month=None,period_end="2032-01-31",period_end_source="printed_installment_window")
        self.assertFalse(evaluate(v,tx("2032-01-20",statement_month=None))["errors"])
        self.assertEqual(v["date"],"2032-01-31")
        v=fee(statement_month=None)
        r=evaluate(v,tx("2032-01-05",statement_month=None),tx("2032-01-07",statement_month=None),tx("2032-02-03",statement_scope="other",statement_month=None))
        self.assertFalse(r["errors"]);self.assertEqual(v["date"],"2032-01-07")
    def test_optional_month_mixed_scope_or_explicit_conflict_blocks(self):
        for other in [tx("2032-01-01",statement_month="2032-01"),tx("2032-01-01",statement_month="2032-99"),tx("2032-01-01",statement_month=None,field_issues={"statement_month":["상충"]})]:
            v=fee(statement_month=None,period_end="2032-01-31",period_end_source="printed_installment_window")
            self.assertTrue(evaluate(v,other)["errors"]);self.assertIsNone(v["date"])

if __name__=="__main__":unittest.main()
