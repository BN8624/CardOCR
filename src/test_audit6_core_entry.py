"""Issue #6: distinguish printed billing month from grouping and other roles."""
import tempfile,unittest,zipfile,xml.etree.ElementTree as ET
from pathlib import Path
from test_audit7_core_entry import CORE,fixture,run_core

NS={"m":"http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
def cells(path):
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        shared=[]
        if "xl/sharedStrings.xml" in z.namelist():
            shared=["".join(x.itertext()) for x in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si",NS)]
        sheet=ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        out={}
        for c in sheet.findall(".//m:sheetData/m:row/m:c",NS):
            v=c.find("m:v",NS)
            val=None if v is None else v.text
            if c.get("t")=="s" and val is not None:val=shared[int(val)]
            out[c.get("r")]=(val,c.get("s"))
        return out

class Audit6CLI(unittest.TestCase):
    def test_printed_billing_month_is_not_scope_month(self):
        self.assertTrue(CORE.is_file())
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td)
            p=fixture("SAMSUNG")
            r=p["rows"][0]
            r.update(statement_month_basis="usage_period_end",
                     usage_period_end_month="2032-06",
                     payment_month="2032-07",printed_statement_month="2032-08")
            rc,s,o=run_core(CORE,p,folder,"good")
            self.assertEqual(rc,0)
            c=cells(o)
            self.assertEqual(c["J1"][0],"\uccad\uad6c\uc6d4")
            self.assertEqual(c["J2"][0],"2032-08")
            self.assertEqual(c["N2"][0],"1000")
            self.assertIn("\uc6d0\ubb38 \uacb0\uc81c\uc6d4: 2032-07",c["I2"][0])
            self.assertIn("\uc6d0\ubb38 \uc774\uc6a9\uae30\uac04 \uc885\ub8cc\uc6d4: 2032-06",c["I2"][0])
            self.assertEqual(len([k for k in c if k.endswith("1")]),21)
            del r["printed_statement_month"]
            rc,s,o=run_core(CORE,p,folder,"strict_missing")
            self.assertEqual(rc,0);self.assertTrue(o.is_file())
            c=cells(o)
            self.assertIsNone(c.get("J2",(None,None))[0])
            self.assertEqual(c["N2"][0],"1000")
            self.assertIn("2032-07",c["I2"][0]);self.assertIn("2032-06",c["I2"][0])
            r["printed_statement_month"]="2032-08"
            r["usage_period_end_month"]="2032-09"
            rc,s,o=run_core(CORE,p,folder,"conflict")
            self.assertEqual(rc,2);self.assertFalse(o.exists())
    def test_missing_optional_month_does_not_bypass_money_or_physical_checks(self):
        for issuer in ("NH","SHINHAN","SAMSUNG","HYUNDAI"):
            with self.subTest(issuer=issuer), tempfile.TemporaryDirectory() as td:
                folder=Path(td); p=fixture(issuer); r=p["rows"][0]
                for k in ("statement_month","statement_month_basis","printed_statement_month"):
                    r.pop(k,None)
                rc,s,o=run_core(CORE,p,folder,"no_month")
                self.assertEqual(rc,0,(issuer,s)); self.assertTrue(o.is_file())
                c=cells(o); self.assertIsNone(c.get("J2",(None,None))[0])
                self.assertEqual(c["N2"][0],"1000")
                r["billed_amount"]=999
                rc,s,o=run_core(CORE,p,folder,"bad_money")
                self.assertEqual(rc,2); self.assertFalse(o.exists())
                r["billed_amount"]=1000; p.pop("physical_pages")
                rc,s,o=run_core(CORE,p,folder,"bad_proof")
                self.assertEqual(rc,2); self.assertFalse(o.exists())

    def test_optional_month_malformed_typed_evidence_and_unproved_selector(self):
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td)
            cases=[
                ("untyped",{"statement_month":"2032-06"}, "2032-06"),
                ("empty",{"statement_month":""}, ""),
                ("bad_basis",{"statement_month_basis":"obsolete"},None),
                ("bad_payment",{"payment_month":"2032-13"},None),
                ("bad_usage",{"usage_period_end_month":"2032-00"},None),
                ("bad_print",{"printed_statement_month":"2032-99"},None),
                ("basis_conflict",{"statement_month":"2032-06","statement_month_basis":"payment_date","payment_month":"2032-07"},"2032-06"),
            ]
            for issuer in ("NH","SHINHAN","SAMSUNG","HYUNDAI"):
                for label,metadata,selector in cases:
                    with self.subTest(issuer=issuer,case=label):
                        p=fixture(issuer);r=p["rows"][0]
                        for k in ("statement_month","statement_month_basis","printed_statement_month"):r.pop(k,None)
                        r.update(metadata)
                        if selector is not None:p["checks"][0]["statement_month"]=selector
                        rc,s,o=run_core(CORE,p,folder,issuer+"_"+label)
                        self.assertEqual(rc,2,(issuer,label,s));self.assertFalse(o.exists())
                        rc,s,o=run_core(CORE,p,folder,issuer+"_"+label+"_review",review=True)
                        self.assertEqual(rc,2);self.assertTrue(s["review_saved"]);self.assertFalse(o.exists())
                p=fixture(issuer);p["checks"][0]["statement_month"]="2032-06"
                rc,s,o=run_core(CORE,p,folder,issuer+"_valid_selector")
                self.assertEqual(rc,0,s);self.assertTrue(o.is_file())

    def test_month_selector_cannot_hide_unclassified_rows_in_same_structure(self):
        import copy
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td);p=fixture("HYUNDAI");r=p["rows"][0];r["statement_scope"]="s1"
            second=copy.deepcopy(r);second.update(source="p1r2",physical_row_id="p1:row2",merchant="VirtualShopB")
            for k in ("statement_month","statement_month_basis","printed_statement_month"):second.pop(k,None)
            p["rows"].append(second);p["physical_pages"][0]["row_ids"].append("p1:row2")
            p["checks"][0].update(statement_month="2032-06",statement_scope="s1")
            # A separate valid overall control does not make a false
            # month-selected subtotal assertion valid.
            p["checks"].append(dict(name="all principal",expected=2000,actual=2000,ok=True,metric="billed_principal"))
            rc,s,o=run_core(CORE,p,folder,"uncertain_selection")
            self.assertEqual(rc,2,s);self.assertFalse(o.exists())
            # Physical scope separates the monthless statement legitimately.
            second["statement_scope"]="s2"
            rc,s,o=run_core(CORE,p,folder,"separate_scope")
            self.assertEqual(rc,0,s);self.assertTrue(o.is_file())

    def test_monthless_ancillary_policy_through_core(self):
        import copy
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td);p=fixture("NH");r=p["rows"][0]
            for k in ("statement_month","statement_month_basis","printed_statement_month"):r.pop(k,None)
            r.update(statement_scope="s1",card="VirtualCard",date_source="printed",date_role="usage")
            fee=copy.deepcopy(r);fee.update(source="p1r2",physical_row_id="p1:row2",merchant="Virtual annual fee",
                original_amount=100,billed_principal=100,billed_amount=100,fee=0,
                type="연회비",date="2032-05-31",date_source="policy_period_end",date_role="ancillary_policy",
                date_blank_eligible=True,date_blank_verified=True,date_blank_evidence="native_raw_render_blank",
                period_end="2032-05-31",period_end_source="printed_installment_window",
                original_date=None,policy_evidence_date="2032-05-31")
            p["rows"].append(fee);p["physical_pages"][0]["row_ids"].append("p1:row2")
            p["checks"][0].update(expected=1100,actual=1100)
            rc,s,o=run_core(CORE,p,folder,"printed_end_no_month")
            self.assertEqual(rc,0,s);self.assertEqual(s["policy_date_rows"],1)
            self.assertIsNone(cells(o).get("J3",(None,None))[0])
            # Known printed month elsewhere in the same logical scope means
            # the monthless fee cannot borrow an unproved date.
            r.update(statement_month="2032-06",statement_month_basis="printed_statement",printed_statement_month="2032-06")
            rc,s,o=run_core(CORE,p,folder,"mixed_month_scope")
            self.assertEqual(rc,2,s);self.assertFalse(o.exists())
            for k in ("statement_month","statement_month_basis","printed_statement_month"):r.pop(k,None)
            for k in ("period_end","period_end_source"):fee.pop(k,None)
            fee.update(date=r["date"],date_source="policy_latest_printed",policy_evidence_date=r["date"])
            rc,s,o=run_core(CORE,p,folder,"latest_no_month")
            self.assertEqual(rc,0,s);self.assertEqual(s["policy_date_rows"],1)

if __name__=="__main__":unittest.main()
