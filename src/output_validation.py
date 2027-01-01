"""Shared local Excel result validation, independent of the GUI."""
import os
import stat
from pathlib import Path
import zipfile

REVIEW_SUFFIX = "_검토필요.xlsx"
NORMAL_STATUSES = {
    "검산통과", "검산통과(무일자 업무규칙)",
    "검산통과(사용자 연월 입력)", "검산통과(사용자 연월·무일자 규칙)",
    "검산통과(할부연도 미확인)", "검산통과(사용자 연월 입력·할부연도 미확인)",
    "검산통과(무일자 업무규칙·할부연도 미확인)",
    "검산통과(사용자 연월 입력·무일자 업무규칙·할부연도 미확인)",
}


def expected_review(normal):
    return normal.with_name(normal.stem + REVIEW_SUFFIX)


def validated_output(rc, summary, normal):
    """Publish only the exact, locally generated XLSX matching core status."""
    if not isinstance(summary, dict):
        raise ValueError("변환 결과 형식 오류")
    errors = summary.get("errors")
    if rc not in (0, 2):
        detail = errors[0] if isinstance(errors, list) and errors else "원본 또는 설치 상태를 확인하세요."
        raise ValueError(str(detail)[:350])
    rows = summary.get("rows")
    if type(rows) is not int or rows < 0 or not isinstance(errors, list):
        raise ValueError("변환 결과 형식 오류")
    review = rc == 2
    if review:
        if (summary.get("review_saved") is not True
                or summary.get("review_totals_partial") is not True
                or summary.get("status") != "검토필요 저장" or not errors):
            raise ValueError("검토 결과를 확인하지 못했습니다.")
        expected = expected_review(normal)
    else:
        if (summary.get("review_saved") is not False or errors or rows == 0
                or summary.get("status") not in NORMAL_STATUSES):
            raise ValueError("정상 결과를 확인하지 못했습니다.")
        n=summary.get("installment_year_unknown_rows",0)
        if type(n) is not int or not 0<=n<=rows or ("할부연도 미확인" in summary["status"]) != (n>0):
            raise ValueError("할부연도 미확인 검산 결과 불일치")
        if n:
            for k,tag in (("user_supplied_period_rows","사용자 연월 입력"),("policy_date_rows","무일자 업무규칙")):
                count=summary.get(k)
                if type(count) is not int or not 0<=count<=rows or (tag in summary["status"])!=(count>0):
                    raise ValueError("할부연도 복합 검산 결과 불일치")
            if n+summary["policy_date_rows"]>rows:
                raise ValueError("할부연도·부속항목 건수 불일치")
        expected = normal
    # Refuse unrelated files, traversal, and mixed normal/review outputs;
    # never publish by following a converter-supplied arbitrary path.
    other = normal if review else expected_review(normal)
    path = summary.get("output")
    if (not isinstance(path, str) or Path(path) != expected or os.path.lexists(other)
            or not expected.is_file()
            or not stat.S_ISREG(expected.lstat().st_mode)):
        raise ValueError("저장 파일과 검산 결과가 일치하지 않습니다.")
    with zipfile.ZipFile(expected) as book:
        if not {"[Content_Types].xml", "xl/workbook.xml"} <= set(book.namelist()) or book.testzip() is not None:
            raise ValueError("Excel 파일이 올바르지 않습니다.")
    return expected, review
