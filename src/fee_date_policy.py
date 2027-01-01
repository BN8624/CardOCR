"""Owner's explicit date rule for verified originally-undated ancillary rows.
Never fill an OCR-missing purchase date, cross a statement/card scope, or alter a printed date.
"""
from datetime import date
import re

POLICY_END="policy_period_end"
POLICY_MAX="policy_latest_printed"
ALLOWED={"연회비","수수료","부수비용","명세서조정","혜택차감"}
BLANK_EVIDENCE={"native_raw_render_blank","explicit_ancillary_section_visible_blank"}
def iso_date(value):
    if not isinstance(value,str) or not re.fullmatch(r"(?:19\d\d|20\d\d|2100)-\d{2}-\d{2}",value):return None
    try:return date.fromisoformat(value).isoformat()
    except ValueError:return None
def valid_month(value):
    return isinstance(value,str) and re.fullmatch(r"(?:19\d\d|20\d\d|2100)-(?:0[1-9]|1[0-2])",value) is not None
def absent_month(value):
    return value is None or isinstance(value,str) and not value.strip()

def matching_card(a,b):
    card=a.get("card")
    if isinstance(card,str) and card.strip():
        return isinstance(b.get("card"),str) and b["card"]==card
    # A parser must prove the logical statement is a single-card statement from
    # the source itself, not infer this from recognized aliases.
    return a.get("statement_card_verified") is True and b.get("statement_card_verified") is True
def append_error(r,msg):
    errors=r.setdefault("errors",[])
    if msg not in errors:errors.append(msg)
def apply_blank_adjustment_dates(result):
    rows=result.get("rows",[])
    if not isinstance(rows,list):return result
    n=0
    for ix,row in enumerate(rows,1):
        loc=f"{ix}행"
        if row.get("date_blank_eligible") is not True:
            # Ordinary missing date must remain missing; parser and Rust guard it.
            continue
        # A recorded original date or a printed date source contradicts
        # the claimed blank, even when the parsed date itself is missing.
        # Do not erase this counterevidence before the Rust verifier sees it.
        original=row.get("original_date")
        if (original is not None and (not isinstance(original,str) or original.strip())
                or row.get("date_source")=="printed"):
            append_error(result,loc+" 원문 이용일 기록과 공란 증거 충돌")
            continue
        if row.get("date_source") in (POLICY_END,POLICY_MAX):
            # Reopening a parsed result does not modify the date again. The
            # independent Rust verifier recomputes the allowed policy result.
            if row.get("date_blank_verified") is True and row.get("date_blank_evidence") in BLANK_EVIDENCE and iso_date(row.get("date")) and row.get("policy_evidence_date")==row.get("date"):
                n+=1
            else:append_error(result,loc+" 기존 업무규칙 날짜 근거 미확인")
            continue
        if row.get("date") not in (None,""):
            append_error(result,loc+" 원문 일자와 날짜 공란 근거 충돌")
            continue
        if row.get("date_blank_verified") is not True or row.get("date_blank_evidence") not in BLANK_EVIDENCE:
            append_error(result,loc+" 부수항목 원문 날짜 공란 미확증")
            continue
        if row.get("type") not in ALLOWED:
            append_error(result,loc+" 날짜 대체 적용 대상의 명시 유형 근거 부족")
            continue
        scope=row.get("statement_scope")
        month=row.get("statement_month")
        if not isinstance(scope,str) or not scope.strip() or not (valid_month(month) or absent_month(month)):
            append_error(result,loc+" 원문 청구 명세서 범위를 확정하지 못해 날짜 대체 금지")
            continue
        scope_rows=[x for x in rows if x.get("statement_scope")==scope]
        if absent_month(month):
            # An absent optional month is safe only in a uniquely identified
            # physical statement scope whose members all lack month evidence.
            # Never borrow a date from another known or ambiguous month.
            members=scope_rows
            if any(not absent_month(x.get("statement_month")) for x in members):
                append_error(result,loc+" 동일 명세서 내 청구월 근거 상충으로 날짜 대체 금지")
                continue
        else:
            members=[x for x in scope_rows if x.get("statement_month")==month]
        if any(x.get("field_issues",{}).get("statement_month") for x in members):
            append_error(result,loc+" 청구월 증거 상충으로 날짜 대체 금지")
            continue
        # Treat inconsistent period observations in the same logical statement
        # as a real data ambiguity; never mask this by picking a later date.
        period_values={x.get("period_end") for x in members if x.get("period_end") not in (None,"")}
        end=row.get("period_end")
        chosen=None;source=None
        if end not in (None,""):
            if (row.get("period_end_source")!="printed_installment_window" or not iso_date(end)
                or len(period_values)>1 or any(x.get("period_end") not in (None,"") and x.get("period_end_source")!="printed_installment_window" for x in members)):
                append_error(result,loc+" 명세서 이용기간 종료일 근거 충돌/미확인")
                continue
            chosen=end;source=POLICY_END
        else:
            if period_values:
                append_error(result,loc+" 다른 원문 구간의 이용기간을 해당 행에 임의 적용하지 않음")
                continue
            dates=[iso_date(x.get("date")) for x in members
                   if x.get("date_source")=="printed" and x.get("date_role")=="usage" and matching_card(row,x)
                   and not x.get("field_issues",{}).get("date") and not x.get("field_issues",{}).get("statement_month")]
            dates=[d for d in dates if d]
            # If source has an explicitly single-card statement, conflicting
            # nonempty aliases are counterevidence, not a reason to copy.
            if not row.get("card") and row.get("statement_card_verified") is True and len({x.get("card") for x in members if isinstance(x.get("card"),str) and x["card"].strip()})>1:
                append_error(result,loc+" 카드 범위 충돌로 날짜 대체 못함")
                continue
            if not dates:
                append_error(result,loc+" 동일 명세서·카드의 유효 원문 이용일 없어 날짜 대체 못함")
                continue
            chosen=max(dates);source=POLICY_MAX
        row["date"]=chosen
        row["date_source"]=source
        row["date_role"]="ancillary_policy"
        row["original_date"]=None
        row["policy_evidence_date"]=chosen
        mark="이용일: 업무규칙(인쇄 일시불·할부 기간 말일)" if source==POLICY_END else "이용일: 업무규칙(동일 명세서·카드 원문 이용일 최댓값)"
        row["note"]=" / ".join(x for x in (row.get("note"),mark) if x)
        n+=1
    result["policy_date_rows"]=n
    return result
