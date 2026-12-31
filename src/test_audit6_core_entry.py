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
        for issuer in ("NH","SHINHAN","SAMSUNG","HYUNDAI","KB"):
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

if __name__=="__main__":unittest.main()
