"""Hyundai #6: synthetic optional billing provenance, not synthetic amount repair."""
import copy,json,os,subprocess,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET
from hyundai_parser import parse,printed_billing_evidence
from test_hyundai_parser import page,cell,tok
from test_hyundai_compact import sample,tok as compact_tok
from test_hyundai_billing import page as billing_page,tok as billing_tok
from hyundai_compact import parse as compact_parse
from hyundai_billing import parse as billing_parse
from dispatch import parse_document
def full(n=1,sm=False):
    p=page(n,sm)
    for row in p['_grid_rows'][:-1]:
        md=row['cells'][0]['primary'][0]
        row['cells'][0]=cell('2031.'+md)
    return p
def attested(month='2031-04',year=2031):
    return dict(start_page=1,statement_month=month,transaction_year=year,attestation=True)
def run(p,v=None):
    return parse(dict(pages=[p],verified_segments=[v] if v else []))
def month_token(p,text,score=1,x=250,y=30):
    t=tok(text,x,y);t['score']=score;p['tokens'].append(t);return p
class MonthEvidence(unittest.TestCase):
    def test_no_print_normal_with_fully_printed_dates_and_controls(self):
        r=run(full())
        self.assertFalse(r['errors'],r['errors'])
        self.assertTrue(all(x['statement_month'] is None and x['printed_statement_month'] is None and 'statement_month' not in x['field_issues'] for x in r['rows']))
        self.assertEqual(len(r['checks']),7)
        self.assertEqual({x['statement_scope'] for x in r['checks'] if x.get('statement_scope')},{'HYUNDAI:segment:1'})
        self.assertTrue(all('statement_month' not in c for c in r['checks']))
        self.assertEqual({x['statement_scope'] for x in r['rows']},{'HYUNDAI:segment:1'})
    def test_valid_label_is_typed_and_not_payment_or_period_inference(self):
        for text in ('청구연월:2031-04','2031년4월 이용대금명세서','명세월:2031/4','청구월:2031.04월'):
            p=month_token(full(),text)
            r=run(p);self.assertFalse(r['errors'],(text,r['errors']))
            x=r['rows'][0]
            self.assertEqual((x['statement_month'],x['printed_statement_month'],x['statement_month_basis']),('2031-04','2031-04','printed_statement'))
        p=full();month_token(p,'결제일2031-04-18');month_token(p,'이용기간2031-03-01~2031-03-31')
        self.assertIsNone(run(p)['rows'][0]['statement_month'])
    def test_malformed_or_low_confidence_explicit_value_not_absent(self):
        for text in ('청구연월:2031-13','청구연월:2031-00','청구연월:2031-04-25','청구연월:2031-04X','청구연월:2031-','2031년14월명세서','청구연월:20O1-04'):
            p=month_token(full(),text)
            r=run(p,attested())
            self.assertTrue(r['errors'],text)
            self.assertIn('statement_month',r['rows'][0]['field_issues'],text)
            self.assertIsNone(r['rows'][0]['statement_month'],text)
        r=run(month_token(full(),'청구연월:2031-04',.5),attested());self.assertIn('statement_month',r['rows'][0]['field_issues'])
    def test_conflicting_explicit_months_never_overridden(self):
        p=month_token(month_token(full(),'청구연월:2031-04'),'명세월:2031-05')
        for v in (None,attested()):
            r=run(p,v)
            self.assertIsNone(r['rows'][0]['statement_month']);self.assertIn('statement_month',r['rows'][0]['field_issues'])
            self.assertTrue(any('상충' in e for e in r['errors']))
    def test_duplicate_equal_month_labels_compatible(self):
        p=month_token(month_token(full(),'청구연월:2031-04'),'명세월:2031.04')
        r=run(p);self.assertFalse(r['errors'],r['errors']);self.assertEqual(r['rows'][0]['printed_statement_month'],'2031-04')
    def test_partial_month_only_not_guessed_and_user_conflict_checked(self):
        p=month_token(full(),'4월 이용대금명세서')
        r=run(p);self.assertIsNone(r['rows'][0]['printed_statement_month']);self.assertFalse(r['errors'])
        r=run(p,attested('2031-05'));self.assertIn('statement_month',r['rows'][0]['field_issues']);self.assertIsNone(r['rows'][0]['statement_month'])
        r=run(p,attested());x=r['rows'][0];self.assertEqual(x['statement_month_basis'],'user_attested');self.assertIsNone(x['printed_statement_month'])
    def test_split_label_nearest_evidence_and_malformed_first_not_skipped(self):
        p=month_token(full(),'청구연월',x=200);month_token(p,'2031-04',x=250)
        self.assertEqual(run(p)['rows'][0]['printed_statement_month'],'2031-04')
        p=month_token(full(),'청구연월',x=200);month_token(p,'2031-13',x=250);month_token(p,'2031-04',x=300)
        self.assertIn('statement_month',run(p,attested())['rows'][0]['field_issues'])
    def test_header_boundary_prevents_merchant_month_pollution(self):
        p=full();month_token(p,'청구연월:2031-12',x=325,y=500)
        p['_grid_rows'][0]['cells'][2]=cell('청구연월:2031-12')
        r=run(p);self.assertFalse(r['errors'],r['errors']);self.assertEqual(r['rows'][0]['merchant'],'청구연월:2031-12');self.assertIsNone(r['rows'][0]['statement_month'])
    def test_two_segments_same_month_independently_scoped(self):
        p=full(1,True);q=full(2,True);q['_grid_rows'][0]['cells'][2]=cell('두번째가상점')
        r=parse({'pages':[p,q]})
        self.assertFalse(r['errors'],r['errors']);self.assertEqual(len(r['rows']),10)
        for scope in ('HYUNDAI:segment:1','HYUNDAI:segment:2'):
            self.assertEqual(sum(x['statement_scope']==scope for x in r['rows']),5)
            self.assertEqual({c.get('metric') for c in r['checks'] if c.get('statement_scope')==scope},{'billed_principal','fee','billed_amount'})
    def continuation(self,left=None,right=None):
        p=full(1,False);q=full(2,False)
        p['_grid_rows']=p['_grid_rows'][:2];q['_grid_rows']=q['_grid_rows'][2:]
        q['tokens']=[t for t in q['tokens'] if t['text'] not in ('결제 상세 내역','총 결제금액','2,098')]
        if left:month_token(p,left)
        if right:month_token(q,right)
        return p,q
    def test_continuation_printed_conflict_marks_all_segment_rows(self):
        p,q=self.continuation('청구연월:2031-04','청구연월:2031-05')
        r=parse({'pages':[p,q]});self.assertEqual(len(r['rows']),5)
        self.assertTrue(all('statement_month' in x['field_issues'] for x in r['rows']))
        self.assertTrue(r['errors'])
    def test_continuation_can_prove_same_open_segment_month(self):
        p,q=self.continuation(None,'청구연월:2031-04')
        r=parse({'pages':[p,q]});self.assertFalse(r['errors'],r['errors'])
        self.assertEqual({x['printed_statement_month'] for x in r['rows']},{'2031-04'})
        self.assertEqual({x['statement_scope'] for x in r['rows']},{'HYUNDAI:segment:1'})
    def test_no_relaxation_of_year_and_amount_controls(self):
        r=run(page(sm=False));self.assertTrue(r['errors']);self.assertIn('date',r['rows'][0]['field_issues'])
        p=full();p['_grid_rows'][-1]['cells'][8]=cell('9999')
        r=run(p);self.assertTrue(any(not c['ok'] for c in r['checks']))
class Alternative(unittest.TestCase):
    def check(self,parser,p,token):
        base=parser({'pages':[copy.deepcopy(p)]})
        self.assertTrue(base['errors'])
        self.assertTrue(all('statement_month' not in x['field_issues'] for x in base['rows']))
        for label in ('2032-04','2032-99'):
            d=copy.deepcopy(p);d['tokens'].append(token('청구연월:'+label,.35,.02))
            r=parser({'pages':[d]})
            self.assertTrue(r['errors'])
            self.assertEqual(len(r['rows']),len(base['rows']))
            if label=='2032-04':
                self.assertTrue(all(x['statement_month_basis']=='printed_statement' for x in r['rows']))
            else:self.assertTrue(all('statement_month' in x['field_issues'] for x in r['rows']))
        d=copy.deepcopy(p);d['tokens'].append(token('청구연월:2032-04',.35,.02))
        r=parser({'pages':[d],'verified_segments':[attested('2032-05',2032)]})
        self.assertTrue(all('statement_month' in x['field_issues'] for x in r['rows']))
        self.assertTrue(all(x['printed_statement_month']=='2032-04' for x in r['rows']))
    def test_compact_metadata_optional_but_source_diagnostic_stays(self):self.check(compact_parse,sample()['pages'][0],compact_tok)
    def test_billing_metadata_optional_but_source_diagnostic_stays(self):self.check(billing_parse,billing_page(),billing_tok)
@unittest.skipUnless(os.environ.get('CARD_OCR_TEST_CORE'),'set actual core exe for CLI integration')
class ActualCLI(unittest.TestCase):
    def result(self,p,missing=False):
        # Independent synthetic witness inventory with known ordered rows.
        # No production witness or shape rules are bypassed outside this fixture.
        ys=[row['y']/p['height'] for row in p['_grid_rows'][:-1]]
        refs=[dict(id=f'p1:{i}',top=y-.006,bottom=y+.006) for i,y in enumerate(ys)]
        with patch('hyundai_legacy_attach.witness',return_value=refs):
            r=parse_document({'schema':1,'pages':[p]},'HYUNDAI')
        if missing:r['physical_pages']=[];r['physical_required_pages']=[]
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);src=d/'in.json';out=d/'out.xlsx';src.write_text(json.dumps(r,ensure_ascii=False),encoding='utf8')
            q=subprocess.run([os.environ['CARD_OCR_TEST_CORE'],str(src),str(out)],capture_output=True,encoding='utf8')
            s=json.loads(q.stdout.splitlines()[-1]);cell=None
            if out.exists():
                ns={'x':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
                with zipfile.ZipFile(out) as z:
                    sheet=ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
                    c=sheet.find(".//x:c[@r='J2']",ns)
                    if c is not None:
                        v=c.findtext('x:v',None,ns)
                        if v is not None and c.get('t')=='s':
                            ss=ET.fromstring(z.read('xl/sharedStrings.xml')).findall('x:si',ns);cell=''.join(ss[int(v)].itertext())
                        else:cell=v
            return q.returncode,out.exists(),cell,s
    def test_monthless_normal_and_printed_j_cell_and_physical_guard(self):
        rc,out,j,s=self.result(full());self.assertEqual(rc,0,s.get('errors'));self.assertTrue(out);self.assertFalse(j)
        rc,out,j,s=self.result(full(sm=True));self.assertEqual(rc,0,s.get('errors'));self.assertTrue(out);self.assertEqual(j,'2031-04')
        rc,out,j,s=self.result(full(),missing=True);self.assertEqual(rc,2);self.assertFalse(out)
        rc,out,j,s=self.result(month_token(full(),'청구연월:2031-13'));self.assertEqual(rc,2);self.assertFalse(out)
if __name__=='__main__':unittest.main()
