# 카드사별 오프라인 평가 게이트

이 도구는 PDF를 읽거나 OCR을 실행하지 않습니다. 원본을 사람이 독립 대조한 정답과 실제 최종 Excel에서 별도로 추출·대응한 결과를 로컬 JSON으로 받아 검증합니다. OCR 자체 출력이나 합계를 정답으로 복사하면 검증이 아닙니다. 원본, 결과, 정답 JSON은 저장소에 올리지 마세요.

## 실행

```powershell
py -3 tools/issuer_evaluation_gate.py C:\local\private\evaluation.json
# 특정 카드만 진단할 때 (전체 통과가 아님)
py -3 tools/issuer_evaluation_gate.py C:\local\private\evaluation.json --issuer NH
py -3 -m unittest discover -s tools -p test_issuer_evaluation_gate.py -v
```

종료 코드 0은 선택 범위 통과, 1은 기준 미달, 2는 잘못된 입력입니다. 전체 판정은 `all_four_issuers=true`와 `pass=true`가 모두 필요합니다. 지원 카드 키는 NH, SHINHAN, HYUNDAI, SAMSUNG입니다.

## 입력 계약

최상위 `schema: 1`, `documents`, `truth`, `candidate`가 필요합니다. 문서 키는 원본 바이트 SHA-256 소문자 64자리이며 문서 값은 `{"issuer":"NH","kind":"source_visual"}`입니다. truth와 candidate는 행 배열입니다. 각 행에 issuer, document, page(1부터), physical_row(쪽 안의 원본 물리행, 1부터), fields를 넣습니다. 취소·조정도 별도 물리행으로 기록합니다. Excel 행 번호나 OCR 문자열만으로 대응하지 마세요. 대응이 불명확하면 수동 확인하고 확정 전에는 통과시키지 않습니다.

fields는 principal(원금), fee(수수료), billed(당월 결제금액) 세 키입니다. truth 값은 `{"state":"value","value":22250}`, 원본의 진짜 빈칸은 `{"state":"blank"}`, 원본 판독 불가는 `{"state":"unknown"}`입니다. 금액은 부호 있는 원 단위 정수만 사용합니다. candidate 값은 `{"status":"approved","value":22250}` 또는 `{"status":"review"}`입니다. 확인된 원본 빈칸만 approved/null로 표현할 수 있습니다. 검토 표시가 된 값은 자동정확도에 넣지 않습니다. 승인하지 않은 불명값은 공란으로 남겨도 오승인은 아닙니다.

원본행 전체를 분모로 하며 unknown은 정답으로 세지 않습니다. 값 정확도는 원본의 확정값과 unknown만 분모에 넣어 진짜 빈칸이 점수를 부풀리지 않게 합니다. 각 카드에서 세 필드와 세 필드 모두 맞은 행의 자동정확도가 각각 96% 이상이어야 합니다. 누락·중복·추가행 및 오승인은 0이어야 합니다. 필드에 실제 수치 정답이 전혀 없으면 통과하지 못합니다. 모르는 값을 승인하면 오승인입니다.

## 한계와 독립 검증

이 도구는 물리행 대응과 정답의 진위를 스스로 입증하지 않습니다. 원본 PDF를 별도로 보고 행·금액을 검토하고, Excel 출력의 승인/검토 상태 및 원본행 대응을 별도 추출기로 검증해야 합니다. 실제 앱 출력용 어댑터는 아직 없습니다. 행별 원본 이미지와 Excel 연결이 없으면 이 도구만으로 실문서 정확도를 인증할 수 없습니다. 날짜·가맹점·다른 열은 이 게이트의 평가 범위가 아닙니다.

개발에 사용한 PDF의 다른 행은 독립 검증이 아닙니다. 새로운 문서/서식 단위 보류 세트로 재검증하고, 카드별 수치와 검토율을 별도 보고하세요. CI는 이 계산기의 합성 테스트만 실행하며 실제 문서나 OCR 모델을 사용하지 않습니다.
