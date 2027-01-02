"""Only explicit, attested user-provided Hyundai statement context.

transaction_year None means the statement crosses a year: each printed month/day
then takes its latest occurrence on or before the attested statement month end.
"""
from __future__ import annotations
import re,json
def scan_date(name):
    """Scan day in an office scanner's file name, SKM_<model>YYMMDDhhmm<n>."""
    from datetime import datetime
    m=re.match(r"SKM_C?\d{3}i?(\d{10})\d(?!\d)",str(name))
    try:day=datetime.strptime(m[1],"%y%m%d%H%M") if m else None
    except ValueError:return None
    return day.date() if day and datetime(2000,1,1)<=day<=datetime.now() else None
def validate_segments(items):
    if not isinstance(items,list) or not items or len(items)>200:
        raise ValueError("현대 연월 입력은 1~200개 구간 목록이어야 합니다.")
    out=[];seen=set()
    for item in items:
        if not isinstance(item,dict) or set(item)!={"start_page","statement_month","transaction_year","attestation"}:
            raise ValueError("현대 연월 입력 형식을 확인하세요.")
        page=item["start_page"];month=item["statement_month"];year=item["transaction_year"]
        if type(page) is not int or not 1<=page<=200 or page in seen:raise ValueError("현대 연월 시작 쪽은 1~200의 서로 다른 번호여야 합니다.")
        if not isinstance(month,str) or not re.fullmatch(r"(?:19\d\d|20\d\d|2100)-(?:0[1-9]|1[0-2])",month):
            raise ValueError("청구월은 YYYY-MM 형식으로 직접 확인한 값을 입력하세요.")
        if year is not None and (type(year) is not int or not 1900<=year<=2100):raise ValueError("이용일 연도는 직접 확인한 4자리 연도여야 합니다.")
        if item["attestation"] is not True:raise ValueError("실제 이용일 연도와 청구월을 직접 확인했다는 입력 동의가 필요합니다.")
        out.append(dict(start_page=page,statement_month=month,transaction_year=year,attestation=True));seen.add(page)
    return sorted(out,key=lambda x:x["start_page"])
def parse_segments_text(text,attested):
    if not isinstance(text,str) or not text.strip():return []
    rows=[]
    for line in re.split(r"[;\n]+",text.strip()):
        m=re.fullmatch(r"\s*(\d{1,3})\s*,\s*((?:19\d\d|20\d\d|2100)-(?:0[1-9]|1[0-2]))\s*(?:,\s*(\d{4})\s*)?",line)
        if not m:raise ValueError("구간 시작 쪽,청구월,이용일 연도를 쉼표로 구분하세요.")
        rows.append(dict(start_page=int(m[1]),statement_month=m[2],transaction_year=int(m[3]) if m[3] else None,attestation=attested))
    return validate_segments(rows)
def load_segments(raw):
    if raw is None:return []
    try:v=json.loads(raw)
    except ValueError:raise ValueError("현대 연월 입력 JSON 형식이 잘못됐습니다.")
    return validate_segments(v)
