# 로컬 가맹점 사전 (독립 기능)

사용자가 원문 증빙을 직접 확인한 정정 후보만 로컬 사용자 저장소에 기록합니다.
조회, 후보 선택, 닫기, 명시 확인 거부는 사전을 변경하지 않습니다.
추천 결과는 dictionary_suggestion, 저장 근거는 user_confirmed입니다.
원문 입력이 기존 앱에서 명시적으로 제공되면 source_linked (읽기 전용),
없으면 user_entered (직접 입력)입니다.
원문 및 정정 문자열은 원래 유니코드 그대로 저장합니다. NFC/대소문자
비교와 문자열 유사도는 제안 검색에만 사용하며 자동으로 선택하지 않습니다.
동명이·여러 정정 후보는 충돌 안내를 표시하고 모두 남깁니다.

- merchant_dictionary.py: 독립 저장/조회 API.
- merchant_dictionary_ui.py: 독립 Tk 화면.
- merchant_app_hook.patch: 기존 src/app.py 버튼/핸들러 추가 예시.
  현재 앱에 선택한 review 원문 가맹점 제공 UI가 없으면 직접 입력합니다.
  선택 원문이 명시적으로 전달되면 open_dialog(parent, raw_merchant=exact_raw,
  issuer=issuer) 호출 가능합니다.
- test_merchant_dictionary.py, test_merchant_ui_model.py: 합성 테스트.

사용자 확인 팝업에는 현재 원문, 정정 상호, 선택 카드사, 사전에만 저장된다는
경고를 표시합니다. 이 기능은 원본 PDF·OCR·Excel·금액·날짜·취소 여부 또는
검산 상태를 수정하지 않습니다. 후보/확인 자체는 해당 거래의 검토 완료나
정상 저장 근거가 아닙니다.

기본 위치: Windows %LOCALAPPDATA%\CardOCR\merchant_dictionary.json,
Linux 사용자 데이터 폴더. 최초 명시 저장 전에는 사전 파일을 만들지
않습니다. 로컬 일반 파일이며 자체 암호화는 없습니다. 회사 승인 보관
정책과 Windows 사용자 권한으로 관리하세요. 상호 문자열이 포함될 수
있으므로 공개 소스나 로그에 넣지 마세요.
원격 드라이브, 링크/재분석 지점이거나 경로 확인 실패면 저장하지 않습니다.
읽기와 쓰기 전 경로를 재검증합니다. 저장은 잠금, 기존 데이터 검증,
같은 폴더 임시파일 fsync, 원자적 교체 순으로 진행합니다.
손상·동시 저장 실패에는 기존 사전을 보존합니다.

독립 모드: python merchant_dictionary_ui.py --dictionary <로컬 사전 파일>.
테스트: python -m unittest test_merchant_dictionary test_merchant_ui_model -v
테스트는 실제 사용자 사전 대신 매번 합성 임시폴더를 사용합니다.
Tk 테스트는 실제 open_dialog와 버튼 콜백을 호출하고 사용자 응답만 모의하며,
화면을 숨긴 상태에서 실행합니다. 외부 OCR/네트워크/신규 패키지 불필요.