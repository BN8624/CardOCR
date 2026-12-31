"""Deterministic synthetic test gate. Full mode is Linux CI only; no model setup/download."""
from __future__ import annotations
import argparse,importlib,importlib.abc,json,os,subprocess,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];SRC=ROOT/'src';NESTED=SRC/'tests'
SCRIPT_TESTS={'test_native_isolation.py','test_source_core_entry.py'}
# Deliberate restricted host set: no OCR, PDFium, CV, Tk or external services.
HOST_MODULES={
 'test_cell_agreement.py','test_dispatch.py','test_fee_date_policy.py','test_gap_recovery_contract.py',
 'test_hyundai_legacy_witness.py','test_input_snapshot.py','test_merchant_dictionary.py','test_nh_h1.py',
 'test_nh_parser.py','test_nh_month_evidence.py','test_shinhan_month_basis.py','test_offline_windows_loopback.py','test_period_context.py',
 'test_shinhan_fee_fresh.py','test_shinhan_kb.py','test_shinhan_physical_contract.py',
 'test_shinhan_row_witness.py','test_shinhan_row_witness_limits.py','test_shinhan_window_review.py',
 'test_hyundai_billing.py','test_hyundai_compact.py','test_hyundai_m2.py','test_hyundai_parser.py'}
FORBIDDEN_HOST={'cv2','numpy','PIL','pypdfium2','rapidocr','onnxruntime','tkinter'}
REQUIRED_METHODS={
 'H1':('test_nh_h1','test_audit'),
 'M2':('test_hyundai_m2','test_numbers'),
 'M3':('test_audit_m3_cli','test_legacy_draft_is_review_only'),
 'M5':('test_windows_trial_snapshot','test_path_swap_cannot_change_validated_bytes'),
 'model absent fail-closed':('test_ocr_worker','test_missing_models_no_output'),
 '#6 direct CLI':('test_audit6_core_entry','test_printed_billing_month_is_not_scope_month'),
 '#7 direct CLI':('test_audit7_core_entry','test_missing_original_proof_blocks_every_issuer'),
 'Drop GUI actual core':('test_drop_app','test_chooser_native_drop_shared_start_busy_and_invalid'),
}
# #6 modules to be supplied by the parser contract fixes. A missing test is a CI failure.
REQUIRED_MODULES={'test_nh_month_evidence','test_samsung_month_provenance','test_shinhan_month_basis','test_nh_optional_month_contract','test_shinhan_optional_month','test_hyundai_month_optional'}
EXPECTED_SKIPS={
 ('test_ocr_worker','test_model_integrity'):'pinned OCR model files absent; tests never download models',
 ('test_ocr_worker','test_scan_blank_second_page_does_not_commit'):'pinned OCR model files absent; tests never download models',
 ('test_merchant_dictionary','test_mock_remote_resolution_denied_on_init_read_and_save'):'Windows path policy',
}
MARKER='CARD_OCR_TEST_RESULT='

def all_paths():
    paths=sorted([*SRC.glob('test_*.py'),*NESTED.rglob('test_*.py')],key=lambda p:p.relative_to(ROOT).as_posix())
    if not paths:raise RuntimeError('No Python test modules discovered')
    names=[p.name for p in paths]
    if len(set(names))!=len(names):raise RuntimeError('Duplicate test module names: ambiguous imports')
    if not SCRIPT_TESTS<=set(names):raise RuntimeError('Required standalone test script missing')
    return paths

class HostImportGuard(importlib.abc.MetaPathFinder):
    def find_spec(self,fullname,path=None,target=None):
        if fullname.split('.')[0] in FORBIDDEN_HOST:
            raise ImportError('Restricted host profile forbids native/OCR/Tk import: '+fullname)
        return None

class Result(unittest.TextTestResult):
    def __init__(self,*args,**kwargs):super().__init__(*args,**kwargs);self.ids=[]
    def startTest(self,test):self.ids.append(test.id());super().startTest(test)

def worker(path,profile):
    path=Path(path).resolve()
    if path not in [p.resolve() for p in all_paths()] or path.name in SCRIPT_TESTS:raise RuntimeError('Unrecognized unittest module')
    sys.dont_write_bytecode=True
    sys.path[:0]=[str(path.parent),str(SRC),str(NESTED)]
    if profile=='host-stdlib':
        if path.name not in HOST_MODULES:raise RuntimeError('Module not authorized for restricted host profile')
        if FORBIDDEN_HOST & set(sys.modules):raise RuntimeError('Native module already imported before host test')
        sys.meta_path.insert(0,HostImportGuard())
    module=importlib.import_module(path.stem)
    if Path(module.__file__).resolve()!=path:raise RuntimeError('Imported wrong test module: '+path.stem)
    suite=unittest.defaultTestLoader.loadTestsFromModule(module)
    if suite.countTestCases()==0:raise RuntimeError('No unittest tests in '+path.stem)
    r=unittest.TextTestRunner(verbosity=2,resultclass=Result).run(suite)
    data={'module':path.stem,'run':r.testsRun,'ids':r.ids,'skipped':[(t.id(),reason) for t,reason in r.skipped],
          'failed':len(r.failures),'errors':len(r.errors),'unexpected_successes':len(r.unexpectedSuccesses),'expected_failures':len(r.expectedFailures),'ok':r.wasSuccessful() and not r.expectedFailures}
    print(MARKER+json.dumps(data,ensure_ascii=True),flush=True)
    return 0 if data['ok'] else 1

def module_method(test_id):
    v=test_id.split('.');return v[0],v[-1]

def parent(profile):
    if profile=='full' and not sys.platform.startswith('linux'):
        raise RuntimeError('Full synthetic gate runs in Linux CI; use --profile host-stdlib for restricted Windows check')
    paths=all_paths();env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',PYTHONUTF8='1',ORT_DISABLE_TELEMETRY='1')
    env['PYTHONPATH']=os.pathsep.join((str(SRC),str(NESTED)))
    if profile=='full':
        empty=env.get('CARD_OCR_MODELS')
        if not empty or not Path(empty).is_dir() or any(Path(empty).iterdir()):
            raise RuntimeError('Full CI requires an explicitly empty CARD_OCR_MODELS directory; no model inference/download in this gate')
    results=[];failures=[];restricted=[];script_results=[]
    for p in paths:
        rel=p.relative_to(ROOT).as_posix()
        if profile=='host-stdlib' and p.name not in HOST_MODULES:
            restricted.append(rel);continue
        print('\n=== '+rel+' ===',flush=True)
        if p.name in SCRIPT_TESTS:
            if p.name=='test_source_core_entry.py' and not Path(env.get('CARD_OCR_TEST_CORE','')).is_file():
                failures.append(rel+': CARD_OCR_TEST_CORE missing');continue
            try:q=subprocess.run([sys.executable,str(p)],cwd=ROOT,env=env,timeout=300)
            except subprocess.TimeoutExpired:failures.append(rel+': timeout');continue
            script_results.append((rel,q.returncode))
            if q.returncode:failures.append(rel+': exit '+str(q.returncode))
            continue
        try:q=subprocess.run([sys.executable,__file__,'--worker',str(p),'--profile',profile],cwd=ROOT,env=env,capture_output=True,encoding='utf-8',errors='replace',timeout=300)
        except subprocess.TimeoutExpired:failures.append(rel+': timeout');continue
        if q.stderr:print(q.stderr,end='' if q.stderr.endswith('\n') else '\n',flush=True)
        lines=q.stdout.splitlines();markers=[x[len(MARKER):] for x in lines if x.startswith(MARKER)]
        for line in lines:
            if not line.startswith(MARKER):print(line,flush=True)
        if len(markers)!=1:
            failures.append(rel+': test runner result missing or ambiguous');continue
        try:r=json.loads(markers[0]);assert r['module']==p.stem and r['run']>0 and len(r['ids'])==r['run']
        except (ValueError,KeyError,AssertionError):failures.append(rel+': invalid test result');continue
        results.append(r)
        if q.returncode or not r['ok']:failures.append(rel+': failed')
    executed={module_method(t) for r in results for t in r['ids']};skips={module_method(t):why for r in results for t,why in r['skipped']}
    for key,why in skips.items():
        if EXPECTED_SKIPS.get(key)!=why:failures.append('Unexpected skip '+str(key)+': '+why)
    if profile=='full':
        for label,key in REQUIRED_METHODS.items():
            if key not in executed or key in skips:failures.append('Required audit test not executed: '+label+' '+str(key))
        for mod in REQUIRED_MODULES:
            if not any(m==mod and (m,t) not in skips for m,t in executed):failures.append('Required #6 test module not executed: '+mod)
        for key in [('test_ocr_worker','test_model_integrity'),('test_ocr_worker','test_scan_blank_second_page_does_not_commit')]:
            if key not in executed or skips.get(key)!=EXPECTED_SKIPS[key]:failures.append('Required explicit model-absent skip missing: '+str(key))
        if len(script_results)!=len(SCRIPT_TESTS):failures.append('Standalone test coverage incomplete')
    total=sum(r['run'] for r in results);skipped=sum(len(r['skipped']) for r in results)
    print('\nSYNTHETIC_TEST_SUMMARY '+json.dumps({'profile':profile,'unittest_modules':len(results),'tests_run':total,'skipped':skipped,'skip_reasons': [{'test':'.'.join(k),'reason':v} for k,v in skips.items()],'standalone_scripts':script_results,'restricted_modules':restricted,'failures':failures},ensure_ascii=True))
    if profile=='host-stdlib':print('Restricted host check is not the full CI gate. Excluded modules are listed above.')
    return 1 if failures or not total else 0

def main():
    p=argparse.ArgumentParser();p.add_argument('--profile',choices=('full','host-stdlib'),default='full');p.add_argument('--worker');a=p.parse_args()
    return worker(a.worker,a.profile) if a.worker else parent(a.profile)
if __name__=='__main__':raise SystemExit(main())




