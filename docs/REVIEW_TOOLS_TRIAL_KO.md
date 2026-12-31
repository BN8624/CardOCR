# 검토 도구 합성 시연 (Windows)

공개 PR #9 d6e6eaef8a8b6837b4ca1006daa1f59d58bc61db 기준 별도 작업판. 정식 릴리스가 아니며 실제 명세서를 사용하지 마세요. 원래 strict 검산 조건 및 #6/#7 미해결 범위는 변경하지 않았습니다.

## 원본 쪽 확인
- 검토 Excel의 최초 셀 위치는 통합 문서 내부 링크입니다. PDF 외부 링크는 없습니다.
- 검토 목록에서 원본 쪽 선택. 변환 당시 PDF SHA-256과 같은 bytes만 표시합니다. 변경/쪽 미확정/다른 결과는 자동 이동하지 않습니다. Excel 정렬 후 셀 주소는 바뀌 수 있어 최초 저장 기준입니다.
- Windows 실제 PDFium 표시/새 화면의 Sandbox 실행은 미검증. 합성 parsed JSON→실제 Rust XLSX→Tk 모의 renderer로 기능을 검증했습니다.

## 로컬 가맹점 사전
- 본 앱 버튼 또는 검토 목록의 가맹점 선택에서 사전 열기. 후보 조회/선택만으로 저장하지 않고 사용자 명시 확인 후 로컬 사전에만 저장합니다.
- 명시 raw_merchant 증거가 있을 때만 읽기전용 원문 전달. 없으면 추정하지 않고 직접 입력. 현 파서는 원문 raw_merchant를 항상 제공하지 않으므로 합성 전달 시연은 실 영역 자동 교정 검증이 아닙니다.
- 동일 오독의 여러 후보는 보존. 실제 OCR, Excel, 금액/날짜, strict 상태 변경 없음.

## 합성 전용 시연
src/test_source_core_entry.py에서 합성 검토 Excel을 실제 저장하고 원본 쪽 선택(모의 표시)→원문 읽기전용→취소 무저장→명시 확인 사전만 저장·Excel bytes 동일을 검사합니다. CARD_OCR_TEST_CORE에 합성 시험용 MSVC core.exe 경로 지정.

Rust 30/30, Python 41/41 (원본 연결 6, 사전 18, 기존 17), 실제 합성 Rust XLSX→GUI 연동 통과. 독립 QA 25/25 (core6, source mock6, 사전 API7, GUI6). 설치/실제 PDFium/OCR 없음. 실 명세서 사용은 승인되지 않았습니다.

## Tesseract 의심 셀 독립 실험 (opt-in)
실제 Tesseract 5.5 Linux CPU 공개 합성 156셀: 날짜 21/24, 금액 39/48 (음수 부호 3 누락), 상호 4/36 완전일치 (공백 제외 21/36), 무효 문자→숫자 13/36. 부호 가림 12/12에서 가상 잘못된 primary와 같은 오답; 11/12 confidence 90 이상. Primary는 가상 시뮬레이션이며 PPv5 실제 A/B가 아님. 상태 agreement78/disagreement59/candidate17/failed2, 자동 확정/변경0. 모듈 단위 22/22. 합성 수치는 실 명세서 정확도가 아님.
 
실험 계약: run_candidate(image_bytes, field_type, raw_primary, engine, source_kind, offline_verified, context, ...) → status(candidate/agreement/disagreement/unavailable/failed), raw_primary, raw_secondary, engine, reason, candidate_only=True, original_value_changed=False, strict_flag_changed=False, source_verified=False, normal_approval=False. 검증된 격리에서 명시 opt-in 실험용. 실제 PDF/Excel 파이프라인에 자동 호출하지 않습니다.
 
소스-only 모듈의 Windows 전달이 완료되지 않았으므로 이 Windows 작업판에는 모듈 없음; 로컬 Tesseract 실행/설치 없음. 기능 3은 독립 실험 상태이며 통합 실행 성공으로 계산하지 않습니다.
