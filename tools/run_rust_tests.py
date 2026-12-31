"""Execute the locked Rust suite and assert required audit regressions ran, not skipped."""
import os,re,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
REQUIRED={
 'H2: row outside scope':'tests::financial_scope_covers_every_row_even_with_physical_inventory',
 '#6: printed billing month':'tests::audit6_printed_billing_month_not_inferred_from_scope',
 '#7: mandatory proof':'review::review_tests::mandatory_row_proof_missing_is_not_normal',
 '#7: after-parser row loss':'review::review_tests::independent_row_inventory_catches_postparser_drop_and_copy',
 '#7: missing parser marker':'tests::audit7_missing_parser_marker_and_inventory_never_normal',
 '#7: detailed/adjustment proof':'tests::audit7_covered_detail_page_and_separate_adjustment_require_proof',
 '#7: missing marker arithmetic':'review::review_tests::missing_required_marker_never_arithmetic_candidate',
 '#7: unread overlap partial sum':'review::review_tests::covered_unread_overlap_never_confirmed_partial_sum',
}
def main():
 env=dict(os.environ,CARGO_TERM_COLOR='never',RUST_BACKTRACE='0')
 p=subprocess.run(['cargo','test','--locked','--manifest-path',str(ROOT/'src/core/Cargo.toml')],cwd=ROOT,env=env,capture_output=True,encoding='utf-8',errors='replace')
 print(p.stderr,end='');print(p.stdout,end='')
 if p.returncode:return p.returncode
 missing=[]
 for label,name in REQUIRED.items():
  if not re.search(r'^test\s+'+re.escape(name)+r'\s+\.\.\.\s+ok\s*$',p.stdout,re.MULTILINE):missing.append(label+': '+name)
 if missing:
  print('Required Rust regression absent, ignored, or not executed: '+', '.join(missing),file=sys.stderr);return 1
 print('REQUIRED_RUST_REGRESSIONS '+str(len(REQUIRED))+'/'+str(len(REQUIRED))+' executed and passed')
 return 0
if __name__=='__main__':raise SystemExit(main())

