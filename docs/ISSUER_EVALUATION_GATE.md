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

최상위 `schema: 1`, `documents`, `truth`, `candidate`가 필요합니다. 문서 키는 원본 바이트 SHA-256 소문자 64자리이며 문서 값은 `{"issuer":"NH","kind":"source_visual"}`입니다. 평가할 원본 전체를 documents에 선언해야 하며, 선택한 카드사의 선언된 문서 중 독립 정답 행이 하나도 없는 문서가 있으면 통과하지 못합니다. 선언 자체에서 빠진 원본 또는 문서 내 정답에서 누락된 행까지 자동 검출하는 것은 아닙니다. truth와 candidate는 행 배열입니다. 각 행에 issuer, document, page(1부터), physical_row(쪽 안의 원본 물리행, 1부터), fields를 넣습니다. 취소·조정도 별도 물리행으로 기록합니다. Excel 행 번호나 OCR 문자열만으로 대응하지 마세요. 대응이 불명확하면 수동 확인하고 확정 전에는 통과시키지 않습니다.

fields는 principal(원금), fee(수수료), billed(당월 결제금액) 세 키입니다. truth 값은 `{"state":"value","value":22250}`, 원본의 진짜 빈칸은 `{"state":"blank"}`, 원본 판독 불가는 `{"state":"unknown"}`입니다. 금액은 부호 있는 원 단위 정수만 사용합니다. candidate 값은 `{"status":"approved","value":22250}` 또는 `{"status":"review"}`입니다. 확인된 원본 빈칸만 approved/null로 표현할 수 있습니다. 검토 표시가 된 값은 자동정확도에 넣지 않습니다. 승인하지 않은 불명값은 공란으로 남겨도 오승인은 아닙니다.

원본행 전체를 분모로 하며 unknown은 정답으로 세지 않습니다. 값 정확도는 원본의 확정값과 unknown만 분모에 넣어 진짜 빈칸이 점수를 부풀리지 않게 합니다. 각 카드에서 세 필드와 세 필드 모두 맞은 행의 자동정확도가 각각 96% 이상이어야 합니다. 누락·중복·추가행 및 오승인은 0이어야 합니다. 필드에 실제 수치 정답이 전혀 없으면 통과하지 못합니다. 모르는 값을 승인하면 오승인입니다.

## 스키마 2: 원문 이용금액까지 평가

스키마 1은 기존 세 금액(원금/수수료/당월결제액)만 평가하며, 보고서의 includes_printed_usage는 false입니다. 스키마 2를 선택하면 기존 세 필드에 original_amount(원문 이용금액)를 추가로 요구하고 includes_printed_usage=true를 표시합니다. Excel 어댑터는 스키마 2에서 F1의 이용금액 제목을 확인하고 F열을 추가로 읽으며, F열 검토 표시도 그대로 반영합니다.

원문에 인쇄된 이용금액(부호 있는 정수, 명시적인 0 포함)은 state=value, 실제 원문 공란은 blank, 판독 불가 또는 근거 부족은 unknown입니다. original_amount의 derived는 원문 인쇄값 대신 계산값만 있는 경우로, 원문 수치의 독립 정답이 아닙니다. unknown/derived는 별도 집계하고 정확도 분모에서 제외하지 않으며 승인으로 계산하지 않습니다. 이 엄격한 원문 평가에서는 해당 필드에 수치 또는 공란을 자동승인하면 근거 없는 승인입니다. 정상 Excel의 빈칸도 원문 공란과 미판독을 구분할 수 없으므로 어댑터는 review로만 처리합니다.

스키마 2의 네 필드 모두와 전체 행 정확도가 카드별 96% 이상이어야 하며, 기존 누락·중복·오승인 금지 조건을 유지합니다. 별도조정은 다른 금액 의미와 물리행 구분이 필요해 여전히 어댑터에서 거부합니다. 따라서 별도조정을 포함한 전체 명세서나 독립 정답이 없는 필드의 정확도를 이 도구만으로 인증할 수 없습니다. 스키마 1과 2의 수치를 혼동하지 마세요.

## 한계와 독립 검증

이 도구는 물리행 대응과 정답의 진위를 스스로 입증하지 않습니다. 원본 PDF를 별도로 보고 행·금액을 검토하고, Excel 출력의 승인/검토 상태 및 원본행 대응을 별도 추출기로 검증해야 합니다. 실제 앱 출력용 어댑터는 아래 로컬 선택 도구를 사용하되, 별도 독립 물리행 대응이 필요합니다. 행별 원본 이미지와 Excel 연결이 없으면 이 도구만으로 실문서 정확도를 인증할 수 없습니다. 날짜·가맹점·다른 열은 이 게이트의 평가 범위가 아닙니다.

개발에 사용한 PDF의 다른 행은 독립 검증이 아닙니다. 새로운 문서/서식 단위 보류 세트로 재검증하고, 카드별 수치와 검토율을 별도 보고하세요. CI는 이 계산기의 합성 테스트만 실행하며 실제 문서나 OCR 모델을 사용하지 않습니다.

## 실제 Excel 읽기 (로컬 선택 도구)

`openpyxl 3.1.5`가 이미 설치된 로컬 Python에서 실행합니다. 앱의 거래내역에는 물리행 ID가 포함되지 않으므로 독립 검토자가 원본에 대응한 매핑을 별도 JSON으로 제공해야 합니다. 순서만 보고 자동 대응하지 않습니다. 매핑 형식은 `schema:1`, `kind:"independent_source_row_mapping"`, `workbook_sha256`(변환 직후 Excel SHA-256), `rows` 배열이며 각 요소는 issuer/document/page/physical_row와 sheet/excel_row를 포함합니다.

```powershell
py -3 tools/issuer_xlsx_adapter.py result.xlsx mapping.json truth.json > private/evaluation.json
py -3 tools/issuer_evaluation_gate.py private/evaluation.json
py -3 -m unittest discover -s tools -p test_issuer_xlsx_adapter.py -v
```

입력 truth.json에는 독립 원본 truth와 documents만 포함합니다(candidate 제외). 어댑터는 실제 Excel의 L/M/N 금액만 읽고 원본 정답을 생성하지 않습니다. 빈 셀은 확정 빈칸과 OCR 누락을 구분할 수 없으므로 항상 review로 처리합니다. 검토본의 검토필요 시트에 명시된 셀은 숫자가 채워져 있어도 review로 처리하고, 행만 지정된 경우 해당 행의 금액 세 칸 모두 보수적으로 review 처리합니다. 모호하거나 범위를 벗어난 위치는 거부합니다. 이는 필드별 평가이며 문서 전체의 정상 저장 여부는 별도로 확인해야 합니다. 해시가 다르거나 물리행 대응이 불완전·중복되거나 수식·잘못된 열·별도조정 시트가 있으면 실패합니다. 별도조정은 다른 금액 의미를 가지므로 추후 별도 스키마 없이는 통과시킬 수 없습니다. 이 도구는 원본 대응의 진위를 입증할 수 없고 CI의 필수 의존성도 추가하지 않습니다.


## Independent physical inventory (schemas 1 and 2)

The existing `pass` remains the selected-issuer financial test, and legacy
manifests without the optional `physical_inventory` remain readable.
To claim a full four-issuer financial inventory pass, use schema 2
(including printed usage; schema 1 cannot satisfy the full criterion), require
`all_four_financial_inventory_pass=true`, or use the CLI flag
`--require-full-inventory` (exit 0 only for that stricter result).

Add a top-level `physical_inventory` object keyed by exactly the SHA-256
document keys declared in `documents`. Example for one document:

```json
{
  "physical_inventory": {
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa": {
      "kind": "independent_source_visual_inventory",
      "page_count": 2,
      "pages": [
        {"page": 1, "physical_rows": [1, 2]},
        {"page": 2, "physical_rows": []}
      ]
    }
  }
}
```

Enumerate every original page, including pages without transactions. Record
each transaction's independently observed physical row ID, not a row list
copied from truth or produced by OCR. Page IDs must cover 1..page_count
exactly once; physical row IDs within a page must be positive and unique.
The evaluator checks consistency against the supplied inventory, not the
PDF itself: completeness of the independent annotation and page count
still requires source verification.

When inventory is present, expected physical keys determine each issuer's
denominator. Missing truth rows are unknown (cannot earn credit), missing
output rows and duplicate outputs remain failures, and unexpected truth
or output keys fail the indicated issuer. In particular, dropping the same
row from both truth and output no longer passes. A scoped issuer can still
pass even if another issuer has incomplete truth; it cannot pass the stricter
four-issuer criterion.

This is still **financial field evaluation**, not full transaction accuracy:
merchant names, dates/years, adjustments outside the mapped transaction
table and document-level verification remain additional independent checks.
A true financial-inventory pass must not be reported as end-to-end 96%.
