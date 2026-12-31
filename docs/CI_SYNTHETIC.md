# CI synthetic regression gate (audit #8)

The repository has a push/pull-request workflow, `synthetic-regression`. It runs the locked Rust suite and every Python unittest module under `src/` and `src/tests/`, plus the two executable synthetic test scripts. Python modules are individually isolated in child processes because the Linux native isolation test is intentionally irreversible within one process. The test runner sets `PYTHONPATH` to the repository `src` and `src/tests`, verifies the imported module path, rejects duplicate module names, missing results, unexpected skips, empty suites, timeouts and failing tests. It also checks that the named audit regressions actually executed.

## Full Linux gate (no model inference or download)

Use Python 3.12, the public hash-locked Linux package dependencies, Rust stable, Tk/Xvfb, libseccomp2. The workflow installs these on the hosted CI runner only, never on the user's PC. The gate requires an explicitly empty model directory; it never invokes model_setup.py. The two model-dependent tests report explicit missing-model skips. A partial or corrupt model installation is not classified as missing and must fail when testing that installation separately in an authorized offline environment. Other unexpectedly skipped tests fail the gate. No customer documents or OCR outputs are included.

From repository root on Linux with the dependencies available:

```sh
export CARD_OCR_MODELS=$(mktemp -d)
export CARD_OCR_TEST_CORE="$PWD/src/core/target/debug/cardocr-core"
export ORT_DISABLE_TELEMETRY=1
cargo build --locked --manifest-path src/core/Cargo.toml
python tools/run_rust_tests.py
xvfb-run -a python tools/run_synthetic_tests.py --profile full
```

For a targeted `src/tests` unittest discovery, include both import roots explicitly (e.g. `PYTHONPATH="$PWD/src:$PWD/src/tests" python -m unittest discover -s src/tests -p 'test_hyundai*.py' -v`). For a full run, use the runner above instead of discovery, because standalone scripts and process-isolation requirements are separate.

## Restricted host check

`python tools/run_synthetic_tests.py --profile host-stdlib` runs an explicit pure-Python allowlist with native/OCR/PDF/Tk import denial. It reports excluded modules and cannot certify the full gate. This is suitable only for authorized non-OCR local checks. It does not install packages or start real OCR, PDFium, GUI or the compiled core.

## Required audit evidence

| Item | Required recurring test |
|---|---|
| H1 | `test_nh_h1.test_audit` |
| H2 | Rust `financial_scope_covers_every_row_even_with_physical_inventory` |
| M2 | `test_hyundai_m2.test_numbers` |
| M3 | `test_audit_m3_cli.test_legacy_draft_is_review_only` (actual Rust CLI, synthetic JSON) |
| M5 | `test_windows_trial_snapshot.test_path_swap_cannot_change_validated_bytes` |
| #6 | NH/Samsung/Shinhan printed-month provenance modules, Rust printed-month guard and direct synthetic CLI |
| #7 | Rust required physical proof, missing marker, adjustment and unread overlap guards; direct synthetic CLI across issuers |

The Rust gate checks named test output for actual `ok`, not merely existence or total count. The Python gate requires the listed test methods to execute without a skip and requires each #6 module to execute an unskipped test. All other synthetic unittest cases run as well. The historical model-dependent 11/11 result is not reproduced or claimed by this no-model CI gate; that requires an independently authorized offline model test with complete synthetic artifacts.

## Merge enforcement and limits

A workflow failure produces a nonzero result; the repository owner must configure GitHub branch protection/rulesets to require the `synthetic-regression / synthetic-regression` check before merging main. Adding YAML alone does not enforce branch protection. This change does not alter repository rules or claim a completed hosted CI run.

The CI workflow is a synthetic regression gate, not actual Windows Sandbox network certification or real statement OCR accuracy certification.
