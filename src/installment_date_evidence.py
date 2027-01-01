"""Review-independent printed month/day evidence for historical installments."""
import re
from datetime import date

def clean_md(raw):
    if not isinstance(raw,str):return None
    m=re.fullmatch(r"([0-9]{1,2})[-./]([0-9]{1,2})",raw.strip())
    if not m:return None
    try:return date(2000,*map(int,m.groups())).strftime("%m-%d")
    except ValueError:return None

def clean_pair(raw,first=False):
    if not isinstance(raw,str):return None
    m=re.fullmatch(r"([0-9]{1,2})[/／]([0-9]{1,2})",raw.strip())
    if not m:return None
    term,step=map(int,m.groups())
    return (term,step) if (1 if first else 2)<=step<=term<=99 else None

def evidence(day,installment,start,end,page,row_id,source,first=False):
    if not row_id or not source:return None
    def readings(cell,normal):
        alt=cell.get("alt") or {}
        if cell.get("edge_ink") or alt.get("edge_ink"):return None
        a,b=cell.get("text"),alt.get("text")
        if not all(type(q) in (int,float) and .85<=q<=1 for q in (cell.get("score"),alt.get("score"))):return None
        if normal(a) is None or normal(a)!=normal(b):return None
        return a,b,cell.get("score"),alt.get("score")
    ds=readings(day,clean_md);ins=readings(installment,lambda raw:clean_pair(raw,first))
    if not ds or not ins:return None
    try:
        if not 25<=(date.fromisoformat(end)-date.fromisoformat(start)).days<=35:return None
    except (TypeError,ValueError):return None
    return dict(primary=ds[0],reread=ds[1],primary_score=ds[2],reread_score=ds[3],installment_primary=ins[0],installment_reread=ins[1],installment_primary_score=ins[2],installment_reread_score=ins[3],start=start,end=end,page=page,row_id=row_id,source=source)
