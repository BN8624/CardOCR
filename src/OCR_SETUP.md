# 오프라인 한국어 OCR 엔진 (개발·장애 진단)

개발용 가상 시험은 직접 빌드한 실행 파일/GUI를 사용하세요. 아래는 독립 OCR 단계를 재현할 때만 필요합니다. OCR의 출력은 **눈으로 읽은 글자 후보**이며, 원본 건수·원금·수수료 검산을 통과했다는 뜻이 아닙니다.

## Windows 10/11, 64비트 CPython 3.12
- 추가 GPU·CUDA가 필요 없습니다. 처음 설치할 때만 공개 Python 패키지와 필요한 경우 공개 모델을 받습니다. 카드 명세서를 열지 않은 상태에서 설치하세요.
- ZIP을 완전히 푼 루트에서 실행(명령 프롬프트):

    py -3.12 -m venv .venv
    .venv\Scripts\python.exe -m pip install --only-binary=:all: --require-hashes -r src\requirements-win312.lock
    .venv\Scripts\python.exe src\model_setup.py

- 이 소스 저장소에는 모델을 동봉하지 않습니다. 모델이 없으면 공식 RapidAI 모델 저장소에서 두 파일만 받아 고정 SHA-256과 각각 비교합니다. 요청에 문서나 판독 정보를 넣지 않습니다. 일반 변환은 모델 자동 다운로드를 차단합니다. **중요: Python 요청 차단이나 ONNX 진단 기능 끄기만으로 Windows 네이티브 라이브러리의 모든 통신을 보증할 수 없습니다.** 가상 PDF 시험 시, 회사가 승인한 송신 차단 환경(네트워크를 비활성화한 Windows Sandbox, 또는 운영 중 네트워크가 물리적으로 끊어진 장비)을 사용하세요. 판독이 종료될 때까지 연결하지 마세요. 이 앱은 Windows 방화벽이나 어댑터 설정을 자동 변경하지 않습니다. 온라인 Windows에서 업로드가 불가능하다는 보장은 하지 않습니다. 이 시험판 Windows에서는 동봉 가상 PDF만 허용하며 실제 업무 PDF는 차단합니다.
- 웹이 차단된 업무 PC: 인터넷이 되는 별도 Windows x64 / Python 3.12 장비에서 같은 잠금 파일로 먼저 `python -m pip download --only-binary=:all: --require-hashes -r src\requirements-win312.lock -d wheels` 실행. wheel 폴더, 모델 파일, 잠금 파일을 옮긴 후 `pip install` 명령에 `--no-index --find-links=wheels`를 추가해 설치할 수 있습니다. 설치 전에 wheel마다 SHA-256을 검사합니다.
- 모델: PP-OCRv5 mobile detector + Korean PP-OCRv5 mobile recognizer (한글 사전 내장), RapidOCR 3.10.1 / ONNX Runtime 1.32.0 CPU. 공급자와 라이선스는 licenses 하위 문서 참고. Python, OCR 라이브러리만으로 동작하며 온라인 추론·LLM 키 설정이 없습니다.
- 일부 Windows에서는 Microsoft Visual C++ 런타임이 필요합니다. Python에서 DLL 오류가 날 때만 사내 승인 절차에 따라 공식 Visual C++ x64 재배포 패키지를 확인하세요. 일반 사용자 권한에서 사용하며 사내 PC에 자동 설치하지 않습니다.

## 개발자용
`python src/ocr_worker.py input.pdf output.json [--dpi 300] [--threads 2] [--render-dir LOCAL_TEMP] [--page-json-dir LOCAL_TEMP]`.
PDFium으로 300dpi 렌더 → 보이는 픽셀에서 문자와 박스 → 모든 OCR 단어와 위치가 일치할 때만 PDF 텍스트층으로 교체. 숨은 불완전 문자층을 단독 사용하지 않습니다. 검출 신뢰도가 낮다고 행을 몰래 제외하지 않습니다. 빈 페이지나 모델 오류는 0원/0건이 아니라 오류입니다. 출력은 모든 쪽 판독 후 원자적으로 교체합니다. 올바른 구조라도 가맹점 철자, 날짜, 숫자는 틀릴 수 있습니다. 워크북 단계의 카드사별 독립 검산이 필요합니다.

`--render-dir` 사용 시 JSON의 `image_path`는 **명세서 페이지 원본을 재구성할 수 있는 로컬 이미지 위치**입니다. `--page-json-dir` 파일에는 민감한 문자열이 포함될 수 있습니다. 진단이 끝나면 결과물과 별도로 안전하게 정리하고 공유하지 마세요. 일반 GUI에서는 앱이 격리된 임시 폴더를 사용합니다.

회귀 테스트: `python -m unittest discover -s src/tests -p test_ocr_worker.py -v`. 인위적인 예시만 시험하며 실제 명세서/가맹점/금액은 포함하지 않습니다.

## Linux에서 강제 네트워크 격리
Linux에는 libseccomp2가 필요합니다. PDF/OCR 단계는 네이티브 라이브러리를 불러오거나 원본을 열기 전에 seccomp를 적용합니다. 임의 대상 프로그램 전체를 감싸려면 `python src/offline_linux.py src/convert.py 입력.pdf 결과.xlsx`를 사용하세요. 해당 프로세스에만 적용하며 호스트 방화벽·다른 앱은 바꾸지 않습니다. 상속된 소켓, 필터 적용 실패, native socket EPERM 미확인 시 중단합니다. 프로토타입에서 합성 자료로만 강제 차단을 검증했습니다. 이 동작은 Windows의 Python 네트워크 감사 훅과 다릅니다.


For the complete no-model synthetic CI gate, see [CI synthetic regression](../docs/CI_SYNTHETIC.md). The worker test above needs preinstalled, hash-verified models for its model-dependent cases; missing models are explicitly skipped. Do not run model setup from CI.

