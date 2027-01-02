# CardOCR · 카드명세서 OCR → Excel

스캔 PDF를 로컬 CPU OCR로 판독하고 카드사별 서식 파서와 Rust 검산으로 Excel을 만드는 개발용 독립 프로토타입입니다. Windows 기본 GUI는 사용자가 선택한 로컬 PDF를 처리합니다. 아직 실제 회계 업무용 완성품은 아닙니다. 공개 소스에는 실제 금융문서, OCR 캐시, 결과 파일, 모델 파일 또는 빌드 실행 파일을 포함하지 않습니다.

## 준비 및 개발 시험
- Windows x64: Python 3.12 x64, 공식 Rust stable toolchain 및 해당 C++ 빌드 도구 설치 후 최초 1회 `build_core_windows.cmd` → `setup_windows.cmd`. 준비가 끝나면 `Start.cmd`로 실행합니다. 이 소스에는 EXE와 ONNX 모델을 동봉하지 않습니다.
- Linux: Python 3.12 및 libseccomp2, Rust stable. 의존성은 `src/requirements-linux-cp312.lock` / `src/requirements-win312.lock`에 해시 고정. `python src/model_setup.py`로 공개 모델 2개를 미리 다운로드·해시 검증한 뒤 `cargo build --manifest-path src/core/Cargo.toml --release --locked`. `src/OCR_SETUP.md` 참고.
- Linux CLI 예시(합성만): `python src/offline_linux.py src/convert.py src/synthetic/synthetic_ok.pdf synthetic_result.xlsx --review --core src/core/target/release/cardocr-core`. `--review`를 생략하면 엄격 정상 저장만 허용합니다.
- 동봉 가상 원본 `synthetic_ok.pdf` 정상2행, `synthetic_bad_total.pdf` 1원 불일치, `synthetic_fee_policy.pdf` 무일자 연회비를 포함한4행. 실패 시 자동 정상 저장 금지; `--review`는 `_검토필요.xlsx`로만 저장합니다. CLI에서는 필요에 따라 별도 출력 폴더를 지정하세요. 구형 --draft 인자는 안전한 --review 별칭이며 미확정 값을 숫자로 저장하는 경로를 제거했습니다.
- Windows Sandbox 관련 스크립트는 **검증된 빌드 릴리스 패키지용**입니다. 소스 체크아웃에서 바로 실행할 수 없고 실제 Windows 동작도 미검증입니다. 원본 공개 저장소 업로드 금지.

## 빠른 자동 변환

Windows에서 최초 준비를 완료한 뒤 `Start.cmd`를 실행하세요. 로컬 PDF 한 개를 끌어놓거나 영역을 클릭하여 선택하면 바로 OCR과 검산을 시작합니다. 인터넷 연결을 끌 필요는 없습니다. 기존 카드사 자동 판별 및 21열 Excel 검토 규칙은 유지합니다.

완료 시 원본 폴더에 `원본명_변환.xlsx` (검산 미통과는 `원본명_변환_검토필요.xlsx`)를 생성합니다. 기존 정상·검토 파일은 덮어쓰지 않고 이름 뒤에 번호를 붙입니다. 별도 저장 폴더가 필요한 경우 `python src/drop_app.py --output-dir "<기존 로컬 폴더>"`를 사용하세요. 기존 상세 검토 GUI는 `python src/app.py`에서 유지합니다. Windows Sandbox 준비 스크립트에서는 매핑된 별도 출력 폴더를 전달합니다.

Windows 기본 GUI는 `convert.py --issuer auto --review --local-pdf`를 호출합니다. 로컬 경로와 이미 설치된 해시 고정 모델만 사용하며 원본 바이트를 검증해 이전 Excel을 덮어쓰지 않습니다. 기존 엄격 가상 시험 모드는 기본 CLI 또는 GUI의 `--strict-trial` 옵션으로 유지됩니다. 변환기는 모델을 자동 다운로드하지 않습니다. 설치가 없거나 모델이 손상됐으면 먼저 설치 절차를 실행하세요.

## 구조
- PDFium raster → RapidOCR 한국어 PP-OCRv5 ONNX CPU → 카드사별 파서 (`src/`) → Rust `src/core/` 독립 검산·Excel. 농협·신한·현대·삼성 특정 서식이 현재 개발 범위이고 기존 KB 코드는 보존되어 있습니다. 모든 발급 서식을 지원한다는 뜻이 아닙니다. 현대 기존 11열의 독립 물리행 증거는 유일한 헤더/종결합계가 확인되는 단일 페이지에 한정하며 단측 OCR이 남으면 검토필요입니다.
- 원문 날짜/월·페이지·행·금액·원금/수수료·청구액·할부/취소·중복 구분. 원본 날짜 없는 명시 연회비 등 부수항목만 동일 명세서의 인쇄 이용기간 말일, 없으면 동일 명세서/카드의 확인된 이용일 최댓값 사용. 원문 날짜가 읽히지 않은 일반 거래는 임의 대체하지 않습니다. 원거래 연도가 인쇄되지 않은 농협 할부는 회차 또는 가까운 연도로 확정하지 않고 원문 월일을 검토 근거로만 표시합니다. 명세서 전체에 연도가 없으면 판독 뒤 창에서 한 번 묻고(현대카드), 60초 동안 답이 없거나 창을 닫으면 스캐너 파일명(`SKM_…`)의 스캔 날짜 이전 가장 최근 명세서로 보고 거래별 연도를 정하며(12월·1월 혼합 포함), 적요에 `연도: 스캔 날짜 기준`을 남깁니다. 2회차 이상 할부, 3건 미만, 75일 넘게 흩어진 묶음은 빈칸으로 둡니다. 스캔 중 잘려 읽을 수 없는 거래 줄은 제자리에 빈 행으로 넣고 적요에 원본 확인을 표시합니다. 같은 거래 목록이 한 번 더 인쇄된 명세서는 벌마다 합계를 따로 대조하고, 뒤의 벌은 지우지 않고 적요에 중복 목록이라고 표시합니다.
- 불확실한 숫자는 0이 아닙니다. 확인된 값은 보존, 미판독 칸은 실제 빈 셀과 노란 표시, 원본 행·페이지·사유·인쇄 총계 판독 후보·확정부분합·차액은 별도 `검토필요` 탭. 단일 역산 참고는 독립 입증된 동일 범위/건수/원문 총계/다른 값에서만 별도 표시하며 메인에 채우지 않습니다.
- 합계나 여러 모델이 같은 값을 낸다는 사실은 정답을 보장하지 않습니다. 독립 원본 물리행 후보와 최종 행의 일대일 대조, 미판독 이후 독립 명세서 보존, 모든 상세행의 원문 금액검산 범위 확인을 추가했습니다. 독립 원본 행이 검출되지 않거나 같은 OCR 오답이 남을 수 있어 실제 전행 완전성을 보장하지 않습니다. 확인되지 않은 행이나 날짜를 창작하지 않습니다.

## 개발 회귀
합성 전용 Python `unittest` 및 Rust `cargo test --locked` 사용. 실제 명세서는 공개 테스트 fixture로 만들거나 이 저장소에 커밋하지 마세요. 설치·모델·보안 실패는 결과 오류로 취급합니다.

## 보안과 모델
`ORT_DISABLE_TELEMETRY=1`을 사전에 설정하고 Python 네트워크 요청을 차단합니다. 모델·패키지는 명시적 설치 단계에서만 내려받고 해시 검사하며 실제 변환에는 외부 API 또는 LLM 호출이 없습니다. Windows 기본 GUI는 사용자가 선택한 로컬 PDF를 불변 바이트로 읽고 해시를 확인합니다. Python 요청 차단은 OS 전체 네이티브 통신 차단을 보장하지 않습니다. 모델 및 의존성 출처 `src/licenses/`와 `src/model_setup.py`, 라이선스 범위 `LICENSING.md`.

가상 회귀 및 공개 이슈별 변경: [안전 회귀 기록](docs/SAFETY_REGRESSION_KO.md), [팀 작업 규칙](docs/TEAM_WORKFLOW_KO.md).


## Synthetic regression CI (#8)

[CI synthetic gate and explicit model-less skip instructions](docs/CI_SYNTHETIC.md).


 
### #6 청구월 직접 원문 근거 합성 대조
신규 synthetic_explicit_month_ok.pdf / synthetic_explicit_month_bad_total.pdf / synthetic_explicit_month_fee_policy.pdf에는 완전한 명시 명세연월을 추가했습니다. 초기 세 PDF는 바꾸지 않았습니다. 명시 청구월이 없으면 J열은 공란으로 두고, 다른 검증에 문제가 없으면 정상 변환합니다. 정상/합계 오류/연회비 정책 종단 대조에는 명시 청구월 추가형을 사용합니다. 이 변경은 실물 목적이 아니며 해시 고정 가상만 허용합니다.
이번 #6 후속 보완 대상은 농협·신한·현대·삼성 4개사입니다. 원문 청구월 미표기는 선택 메타데이터로 남겨 J열을 비웁니다. 명시된 월의 형식 오류, 서로 상충하는 같은 역할의 월, 잘못된 검산 월 근거는 정상 저장을 차단합니다. 금액 검산은 확인된 물리 쪽/명세서 구간으로 분리하며, 월을 검산 조건에 사용하는 경우 타입과 원문 또는 사용자 확인 근거가 유효해야 합니다. 연회비 등 원문 무일자 행은 월이 없어도 동일 물리 명세서 범위·직접 인쇄 이용기간 말일(없으면 같은 카드의 가장 늦은 직접 인쇄 이용일) 근거가 충분한 경우에만 기존 날짜 정책을 적용합니다. 상충·혼합 월, 미확인 범위, 원본 공란 미확인은 차단합니다. 국민카드 파서는 기존 공개 be96c0a 기준을 유지하며 기존 회귀시험도 삭제하지 않습니다. 이 검증은 합성 자료/직접 CLI와 CI 범위이며 실물 재검증 또는 정상 변환율 보증이 아닙니다.
