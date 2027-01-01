"""농협 카드 명세서 국문 상세표 파서. 원문에 없는 날짜·금액을 합계로 역산하지 않는다."""
from __future__ import annotations
from pipeline_errors import OCRFatalError
from nh_table_scope import detect_appendix, safe_appendix_only

from collections import defaultdict
import math
from datetime import date as Date
from statistics import median
import re
import unicodedata


def folded(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(value)))


def amount(text):
    """Read one signed whole-won amount; strict format, excluding OCR guessed digits."""
    raw = unicodedata.normalize("NFKC", str(text))
    # Two numeric boxes concatenated on one baseline must not become one amount.
    if re.search(r'\d\s+\d',raw):return None
    s = folded(raw).replace("−", "-").replace("–", "-")
    if not s:
        return None
    if s.endswith("원"):
        s = s[:-1]
    if re.fullmatch(r"\(\d[\d,]*\)", s):
        s = "-" + s[1:-1]
    if not re.fullmatch(r"[+\-]?(?:0|[1-9]\d*|[1-9]\d{0,2}(?:,\d{3})+)", s):
        return None
    return int(s.replace(",", ""))


def iso_date(text):
    s = folded(text)
    m = re.fullmatch(r"((?:19|20)?\d\d)[.\-/년](\d{1,2})[.\-/월](\d{1,2})(?:일|\.)?", s)
    if not m:
        return None
    y,mo,d = map(int,m.groups())
    if len(m[1]) == 2:
        y += 2000
    try:
        return Date(y,mo,d).isoformat()
    except ValueError:
        return None


def baseline_lines(tokens):
    """Join boxes in the same printed line via relative height and intersection."""
    out=[]
    for t in sorted(tokens, key=lambda a:(a["y"], a["x"])):
        best = None
        for g in reversed(out):
            if t["y"] - g[0] > max(0.025, 1.5*t["h"]):
                break
            if abs(t["y"]-g[0]) <= 0.6 * max(0.003, min(g[1], t["h"])):
                best=g
                break
        if best is None:
            out.append([t["y"], t["h"],[t]])
        else:
            best[2].append(t)
            best[0] = median(x["y"] for x in best[2])
            best[1] = median(x["h"] for x in best[2])
    return [sorted(g[2], key=lambda t:t["x"]) for g in sorted(out,key=lambda g:g[0])]


def normalize(pg):
    w,h = pg["width"], pg["height"]
    result=[]
    for token in pg.get("tokens",[]):
        box = token.get("box",[])
        if len(box)!=4 or not token.get("text","").strip():
            continue
        a,b,c,d = box
        if c < a or d < b:
            continue
        result.append(dict(s=str(token["text"]).strip(),x=(a+c)/(2*w),y=(b+d)/(2*h),left=a/w,
                           right=c/w,h=(d-b)/h,top=b/h,bottom=d/h,score=float(token.get("score",0))))
    return result

# 기준은 거래값이 아닌 확인된 서식의 인쇄 열 위치. 실제 페이지의 머리글로 이동/크기를 보정.
_HEADERS={"가맹점명":.235,"이용금액":.415,"원금":.633,"수수료":.716,"구분":.772,"결제후잔액":.896}
_BOUNDS=[.047,.104,.364,.463,.547,.584,.685,.746,.802,.850,.95]
_KEYS=['day','merchant','original','benefit','install','principal','fee','kind','points','remaining']


def _header_tokens(tok):
    early=[t for t in tok if t['y']<.16 and folded(t['s']) in _HEADERS]
    if len({folded(t['s']) for t in early})>=3:return early
    # Displaced tables require a single complete ordered header, plus a
    # dated transaction and terminal amount total in that same table.
    roles={k:[t for t in tok if folded(t['s'])==k] for k in _HEADERS}
    if any(len(v)!=1 for v in roles.values()):return []
    head=[roles[k][0] for k in _HEADERS]
    if (any(not math.isfinite(t['score']) or not .80<=t['score']<=1 for t in head)
        or max(t['y'] for t in head)-min(t['y'] for t in head)>.04
        or any(a['right']>b['left'] for a,b in zip(head,head[1:]))):return []
    bounds=_fit_alignment(head)
    if not bounds:return []
    top=min(t['top'] for t in head);bottom=max(t['bottom'] for t in head)
    seen=0;totals=0
    for line in baseline_lines(tok):
        y=median(t['y'] for t in line); cells=generic(line,bounds); kind=summary(line)
        dated=bool(printed_date_parts(cells['day']) and cells['merchant'] and amount(cells['principal']) is not None)
        if y<top and (dated or kind or any(amount(cells[k]) is not None for k in ('original','principal','fee'))):return []
        if y<=bottom:continue
        if kind=='total':
            if not seen or any(amount(cells[k]) is None for k in ('principal','fee')):return []
            totals+=1
        elif dated:
            if totals:return []
            seen+=1
    return head if seen and totals==1 else []


def alignment(tok):
    return _fit_alignment(_header_tokens(tok))


def _fit_alignment(head):
    pts=[(_HEADERS[folded(t['s'])],t['x']) for t in head]
    if len({p[0] for p in pts})<3:return None
    slopes=[(y-v)/(x-u) for x,y in pts for u,v in pts if x-u>.12]
    if not slopes:return None
    scale=median(slopes); offset=median(b-scale*a for a,b in pts)
    if not .75<scale<1.25 or max(abs(b-offset-scale*a) for a,b in pts)>.027:return None
    return [offset+scale*x for x in _BOUNDS]


def joined(line):return ''.join(folded(t['s']) for t in line)


def split_left(text):
    # Prefer the full printed date before considering month/day. Never split
    # a four-digit year or a year-month-day token into a short date.
    t=text.strip()
    for pattern in (
        r'^\s*((?:19|20)?\d{2}\s*[/.-]\s*\d{1,2}\s*[/.-]\s*\d{1,2})(?![/.-]\d)(.*)$',
        r'^\s*(\d{1,2}\s*[/.-]\s*\d{2})(?![/.-]\d{1,2})(.*)$',
    ):
        m=re.match(pattern,t)
        if m:return m.group(1),m.group(2).strip()
    return '',t


def printed_date_parts(text):
    """Return only printed components; do not supply a missing year."""
    raw=folded(text)
    full=iso_date(raw)
    if full:
        y,m,d=map(int,full.split('-'))
        return (y,m,d)
    m=re.fullmatch(r'(\d{1,2})[/.-](\d{1,2})',raw)
    if not m:return None
    mo,dy=map(int,m.groups())
    try:Date(2000,mo,dy) # validate month/day, including potential leap-day
    except ValueError:return None
    return (None,mo,dy)


def date_in_statement(text,month,period,inst):
    parts=printed_date_parts(text)
    if not parts:return None
    yr,mo,dy=parts
    if yr is not None:
        full=Date(yr,mo,dy).isoformat()
        if period and (full>period[1] or (not inst and full<period[0])):return None
        return full
    # The installment's original purchase may predate the printed statement
    # window. Neither a term/round nor a nearby MM/DD proves its source year.
    # This also covers explicitly labelled 1/1 and late postings/corrections.
    if inst or not period:return None
    try:start,end=map(Date.fromisoformat,period)
    except (TypeError,ValueError):return None
    if start>end:return None
    candidates=[]
    for y in range(start.year,end.year+1):
        try:dt=Date(y,mo,dy)
        except ValueError:continue
        if start<=dt<=end:candidates.append(dt.isoformat())
    return candidates[0] if len(candidates)==1 else None


def _cover_claims(tok):
    """Parse each actual printed month/date claim; absence is not malformed.
    Never manufacture a printed billing month from payment or transaction dates.
    """
    titles=[t for t in tok if t['y']<.23 and '이용대금명세서' in folded(t['s'])]
    # Do not mistake explanatory prose (결제일에, 결제일이...) for the
    # labelled payment-date field. A label with malformed following date
    # characters or a standalone label still counts as present evidence.
    def payment_claim(t):
        text=folded(t['s'])
        if not text.startswith('결제일'):return False
        rest=text[len('결제일'):]
        # Known grammatical particles belong to explanatory prose, not the
        # payment date label. Every other following value is a claim: an
        # unreadable value (including X/?) must not be silently omitted.
        return not re.match(r'^(?:은|는|이|에|부터|까지|당일|이후|전에|후에|마다|과|와)',rest)
    payments=[t for t in tok if payment_claim(t)]
    printed=set();hints=set();pay=None;bad=False
    for token in titles:
        title=folded(token['s'])
        pre,_,post=title.partition('이용대금명세서')
        # Recognize the established title formats: M월 and YYYY년M월.
        # A non-date decoration is harmless; damaged/extra date-like
        # metadata is not an absent month.
        claim=re.search(r'(?:(20\d{2})년)?(\d{1,2})월$',pre)
        prefix=pre[:claim.start()] if claim else pre
        if '이용대금명세서' in post or re.search(r'[0-9년월]',prefix+post):
            bad=True;continue
        if not claim:continue
        q=token['score']
        if not math.isfinite(q) or not .80<=q<=1:
            bad=True;continue
        month=int(claim[2])
        if not 1<=month<=12:
            bad=True;continue
        hints.add(month)
        if claim[1]:
            try:printed.add(Date(int(claim[1]),month,1).strftime('%Y-%m'))
            except ValueError:bad=True
    if len(payments)==1:
        token=payments[0];q=token['score']
        m=re.fullmatch(r'결제일[:：]?(20\d\d)년(\d{1,2})월(\d{1,2})일',folded(token['s']))
        if m and math.isfinite(q) and .80<=q<=1:
            try:pay=Date(*map(int,m.groups())).strftime('%Y-%m')
            except ValueError:bad=True
        else:bad=True
    elif payments:
        # Distinct or duplicate payment-date detections are not unique
        # physical evidence. Preserve the existing duplicate-payment veto.
        bad=True
    printed_ym=next(iter(printed)) if len(printed)==1 else None
    hint=next(iter(hints)) if len(hints)==1 else None
    conflict=(len(printed)>1 or len(hints)>1 or
              (printed_ym is not None and pay is not None and printed_ym!=pay) or
              (hint is not None and pay is not None and hint!=int(pay[-2:])))
    return dict(titles=titles,printed=printed_ym,payment=pay,hint=hint,bad=bad or conflict)


def cover_data(tok):
    claims=_cover_claims(tok)
    if not claims['titles']:return None
    # A fully printed title or independent payment date can identify an
    # internal monetary grouping. No title-month claim is required.
    month=None if claims['bad'] else claims['printed'] or claims['payment']
    a=[t for t in tok if '입금하실금액' in folded(t['s'])]
    exp=None
    if len(a)==1:
        a=a[0];cand=[t for t in tok if 0<t['y']-a['y']<.09 and abs(t['x']-a['x'])<.09 and amount(t['s']) is not None]
        if cand:exp=amount(min(cand,key=lambda t:t['y'])['s'])
    return month,exp


def cover_month_evidence(tok, scope_month):
    """Retain independently printed evidence even if other claims conflict."""
    claims=_cover_claims(tok);printed=claims['printed'];payment=claims['payment']
    basis=None
    if not claims['bad'] and scope_month:
        if scope_month==printed:basis='printed_statement'
        elif scope_month==payment:basis='payment_date'
    return dict(statement_month_basis=basis,printed_statement_month=printed,payment_month=payment),claims['bad']


def _main_period_text(text):
    text=folded(text)
    cash=re.search(r'단기카드대출|현금서비스',text)
    return text[:cash.start()] if cash else text


def _period_header_token(t,tok):
    head=_header_tokens(tok)
    if head and any(h['y']>=.16 for h in head):
        top=min(h['top'] for h in head)
        return max(0,top-.12)<=t['bottom']<=top
    return t['y']<.2


def _period_claim_token(t,tok):
    """An explicit printed range label, not a sentence mentioning the period.

    Separators, date starts and a standalone label remain claims even if the
    following date is malformed. Korean grammatical continuations are prose,
    not alternate claim labels unless an explicit label appears separately.
    """
    text=folded(t['s'])
    if '이용기간' not in text or not _period_header_token(t,tok):return False
    if re.search(r'이용기간(?:$|[:\[\(]|[0-9])',text):return True
    label=re.match(r'^(?:\[?일시불/할부\]?[:：]?)?이용기간',text)
    if label:
        suffix=text[label.end():]
        return not suffix.startswith(('에','은','는','을','를','이','의','별','동안','내에','내의'))
    return False


def direct_period_end_month(tok):
    """Only this physical page's explicit date range, independent of active period inheritance."""
    labels=[t for t in tok if _period_claim_token(t,tok)]
    if len(labels)!=1 or labels[0]['score']<.80:return None
    rg=r'(20\d\d)[./-](\d{1,2})[./-](\d{1,2})\.?[~∼～~-]+(20\d\d)[./-](\d{1,2})[./-](\d{1,2})'
    matches=list(re.finditer(rg,_main_period_text(labels[0]['s'])))
    if len(matches)!=1:return None
    try:
        start=Date(*map(int,matches[0].groups()[:3]))
        end=Date(*map(int,matches[0].groups()[3:]))
    except ValueError:return None
    if start>end:return None
    return end.strftime('%Y-%m')


def period_on_page(tok):
    rg=r'(20\d\d)[./-](\d{1,2})[./-](\d{1,2})\.?[~∼～~-]+(20\d\d)[./-](\d{1,2})[./-](\d{1,2})'
    for t in tok:
        if _period_claim_token(t,tok):
            m=re.search(rg,_main_period_text(t['s']))
            if m:
                try:return [Date(*map(int,m.groups()[:3])).isoformat(), Date(*map(int,m.groups()[3:])).isoformat()]
                except ValueError:return None
    return None


def period_claim_conflict(tok):
    """Missing optional header is not a malformed printed date range.
    When present, each main 이용기간 claim must be a valid, ordered calendar
    range and agree with other main claims. A separately labelled cash-advance
    range is another role, not an alternate main period.
    """
    labels=[t for t in tok if _period_claim_token(t,tok)]
    if not labels:return False
    rg=r'(20\d\d)[./-](\d{1,2})[./-](\d{1,2})\.?[~∼～~-]+(20\d\d)[./-](\d{1,2})[./-](\d{1,2})'
    known=set()
    for t in labels:
        text=folded(t['s'])
        # Exclude an explicit secondary cash-service role from the main
        # installment range. This does not convert it into a billing month.
        cash=re.search(r'단기카드대출|현금서비스',text)
        if cash:
            text=text[:cash.start()]
        matches=list(re.finditer(rg,text))
        if not matches:
            if cash and not re.search(r'\d|일시불|할부',text):continue
            return True
        if len(matches)!=1 or not math.isfinite(t['score']) or not .80<=t['score']<=1:return True
        try:
            d1=Date(*map(int,matches[0].groups()[:3]))
            d2=Date(*map(int,matches[0].groups()[3:]))
        except ValueError:return True
        if d1>d2:return True
        known.add((d1,d2))
    return len(known)>1


def generic(line,bounds):
    res={k:'' for k in _KEYS}
    for t in line:
        if t['right']<bounds[0] or t['left']>bounds[-1]:continue
        if t['left'] < bounds[1]-.008 and t['x']<bounds[2]:
            d,mer=split_left(t['s'])
            if d:res['day']=d
            elif t['x']<bounds[1]:res['day']=(res['day']+' '+t['s']).strip();continue
            if mer:res['merchant']=(res['merchant']+' '+mer).strip()
            continue
        for j,(lo,hi) in enumerate(zip(bounds,bounds[1:])):
            if lo<=t['x']<hi:
                k=_KEYS[j];res[k]=(res[k]+' '+t['s']).strip();break
    return res


def summary(line):
    # OCR can place a label and value in a single box. Only exact label or labelled
    # subtotal at left counts; merchant names containing 합계 are never footers.
    l=''.join(folded(t['s']) for t in line if t['left']<.28 and t['x']<.37)
    if re.match(r'^소계(?:\(|:|$)',l):return 'subtotal'
    if l in ('합계','총계','총합계'):return 'total'
    return None


def table_scope(tok, lines=None):
    # Share the non-billing boundary with parser and source-row witness.
    lines=baseline_lines(tok) if lines is None else lines
    appendix=detect_appendix(lines)
    prefix=[t for t in tok if appendix.contains(t)]
    primary_lines=baseline_lines(prefix)
    bounds=alignment(prefix)
    only=safe_appendix_only(appendix,primary_lines,bounds)
    # An uncertain heading *after* an already recognized final total cannot
    # add billing rows. Before it, require review rather than claim coverage.
    closed=any(summary(line)=='total' for line in primary_lines)
    ambiguous=appendix.present and not appendix.confirmed and (not closed or appendix.resumed_primary)
    return appendix,prefix,primary_lines,bounds,only,ambiguous


def _coverless_table(tok, lines, bounds):
    """Strict detailed layout evidence, not a billing-scope or issuer proof."""
    if not bounds:return False
    headers={k:[t for t in _header_tokens(tok) if folded(t['s'])==k]
             for k in _HEADERS}
    if any(len(v)!=1 for v in headers.values()):return False
    ordered=[headers[k][0] for k in _HEADERS]
    if (any(not math.isfinite(t['score']) or not .80<=t['score']<=1 for t in ordered)
        or max(t['y'] for t in ordered)-min(t['y'] for t in ordered)>.04
        or any(a['x']>=b['x'] for a,b in zip(ordered,ordered[1:]))):return False
    bottom=max(t['bottom'] for t in ordered)
    for line in lines:
        if median(t['y'] for t in line)<=bottom or summary(line):continue
        cells=generic(line,bounds)
        if (printed_date_parts(cells['day']) and cells['merchant']
            and amount(cells['principal']) is not None):return True
    return False


def coverless_detail_signature(pg):
    """Only for auto-routing ambiguous brandless detail, always review-only."""
    tok=normalize(pg)
    appendix,pts,lines,bounds,only,ambiguous=table_scope(tok)
    if only or ambiguous or not _coverless_table(pts,lines,bounds):return False
    if period_claim_conflict(pts) or period_on_page(pts) is None:return False
    totals=[generic(line,bounds) for line in lines if summary(line)=='total']
    return len(totals)==1 and all(amount(totals[0][k]) is not None for k in ('principal','fee'))


def coverless_merchant_indices(pg):
    """Indices whose entire OCR box belongs to an independently dated NH row.

    This is only a routing cue for the strict coverless layout. Combined
    date/merchant boxes, overlaps, duplicates, headers, and footer prose are
    deliberately not suppressed. The parser and physical-row checks still run.
    """
    if not coverless_detail_signature(pg):return False,set()
    tok=normalize(pg)
    _,pts,lines,bounds,_,_=table_scope(tok)
    header_bottom=max(t['bottom'] for t in _header_tokens(pts))
    def reliable(t):
        return math.isfinite(t['score']) and .80<=t['score']<=1
    def within(t,lo,hi):
        return lo<=t['left']<t['right']<=hi
    def key(t):
        return (t['s'],t['left'],t['right'],t['top'],t['bottom'])
    raw={}
    for i,t in enumerate(pg.get('tokens',[])):
        n=normalize(dict(width=pg['width'],height=pg['height'],tokens=[t]))
        if n:raw.setdefault(key(n[0]),[]).append(i)
    ignored=set()
    for line in lines:
        y=median(t['y'] for t in line)
        if y<=header_bottom:continue
        kind=summary(line)
        if kind=='total':break
        if kind or y>.947:continue
        date=[t for t in line if reliable(t) and within(t,bounds[0],bounds[1])
              and printed_date_parts(t['s'])]
        principal=[t for t in line if reliable(t) and within(t,bounds[5],bounds[6])
                   and amount(t['s']) is not None]
        if len(date)!=1 or len(principal)!=1:continue
        cells=generic(line,bounds)
        if (printed_date_parts(cells['day'])!=printed_date_parts(date[0]['s'])
            or amount(cells['principal'])!=amount(principal[0]['s'])):continue
        for t in line:
            if reliable(t) and within(t,bounds[1],bounds[2]):
                indices=raw.get(key(t),[])
                if len(indices)==1:ignored.add(indices[0])
    return True,ignored


def coverless_notice_indices(pg):
    """Strict, routing-only exception for explicitly labelled post-total prose."""
    if not coverless_detail_signature(pg):return set()
    tok=normalize(pg)
    _,pts,lines,_,_,_=table_scope(tok)
    totals=[line for line in lines if summary(line)=='total']
    if len(totals)!=1:return set()
    bottom=max(t['bottom'] for t in totals[0])
    suffix=[]
    for i,t in enumerate(pg.get('tokens',[])):
        n=normalize(dict(width=pg['width'],height=pg['height'],tokens=[t]))
        if not n:continue
        t=n[0]
        if t['bottom']>bottom:
            # A crossing box, additional footer line, or later table is not proof.
            if t['top']<=bottom:return set()
            suffix.append((i,t))
    if len(suffix)!=1:return set()
    i,t=suffix[0]
    if not (math.isfinite(t['score']) and .80<=t['score']<=1 and
            0<=t['left']<t['right']<=1 and bottom<t['top']<t['bottom']<=1):
        return set()
    # Explicitly says "other card issuers"; allow only a list of names,
    # not a statement heading, transaction, or other free-form content.
    label=r'타\s*카드사\s*이용\s*안내\s*[:：]\s*'
    brand=r'(?:현대카드|신한카드|삼성카드|KB국민카드|국민카드)'
    if not re.fullmatch(label+brand+r'(?:[\s,·/]+'+brand+r')*',t['s']):
        return set()
    return {i}


def parse(doc):
    out=dict(issuer='NH',layout='농협 이용대금명세서·당월 결제하실 금액 상세표',rows=[],checks=[],errors=[],
             warnings=[],covered_pages=[],excluded_pages=[])
    errors=out['errors'];checks=out['checks']
    def issue(row,field,reason):
        items=row.setdefault('field_issues',{}).setdefault(field,[])
        if reason not in items:items.append(reason)
        if field in ('billed_principal','fee'):
            d=row['field_issues'].setdefault('billed_amount',[])
            if '원금 또는 수수료 미확정' not in d:d.append('원금 또는 수수료 미확정')
        if field in ('original_amount','billed_principal'):
            d=row['field_issues'].setdefault('cancel',[])
            if '이용액 또는 원금 부호 미확정' not in d:d.append('이용액 또는 원금 부호 미확정')
    active=None; rereader=None; seen_months=set(); seen_period_scopes={}; seen_account=None
    def ck(name,expect,got,**scope):
        # Even an incomplete comparison belongs in the review workbook.
        # Missing printed total or contribution is None, never 0 or a passed check.
        ok=expect is not None and got is not None and expect==got
        checks.append(dict(name=name,expected=expect,actual=got,ok=ok,**scope))
        if expect is None or got is None:errors.append(f'{name}: 원문 또는 내역 금액을 읽지 못했습니다.')
        elif not ok:errors.append(f'{name} 불일치')
    def close():
        if active is None:return
        mo=active['month'] or f"표지 {active['cover_page']}쪽 (청구월 원문 없음)";rr=active['rows']
        if active['footer_total'] is None or active['footer_seen']!=list(range(1,(active['footer_total'] or 0)+1)):
            errors.append(f'{mo} 발행 쪽번호/전체 쪽수를 연속 확인하지 못했습니다.')
        if not rr:errors.append(f'{mo} 이용 상세행 없음')
        if active['total'] is None:errors.append(f'{mo} 마지막 상세 합계를 찾지 못했습니다.')
        else:
            for key,nm,i in [('billed_principal','당월 원금',0),('fee','당월 수수료',1)]:
                got=sum(r[key] for r in rr) if all(r[key] is not None for r in rr) else None
                ck(mo+' '+nm,active['total'][i],got,metric=key,statement_month=active['month'],statement_scope=active['scope'])
                if active.get('total_direct', [False,False])[i] and checks[-1]['ok']:checks[-1]['printed_control_verified']=True
        got=sum(r['billed_amount'] for r in rr) if all(r['billed_amount'] is not None for r in rr) else None
        if not active.get('provisional'):
            ck(mo+' 표지 청구액',active['cover'],got,metric='billed_amount',statement_month=active['month'],statement_scope=active['scope'])
    for pg in doc.get('pages',[]):
        n=pg['page'];tok=normalize(pg);lines=baseline_lines(tok)
        footer=[]
        for t in tok:
            if t['y']>.90:
                footer.extend((int(a),int(b)) for a,b in re.findall(r'\[(\d{1,3})/(\d{1,3})\]PAGE',folded(t['s']).upper()))
        foot=footer[0] if len(footer)==1 and 1<=footer[0][0]<=footer[0][1] else None
        cov=cover_data(tok)
        appendix,primary_tokens,primary_lines,bounds,appendix_only,ambiguous=table_scope(tok,lines)
        detailed_start=bool(n==1 and active is None and not appendix_only and not ambiguous
                            and _coverless_table(primary_tokens,primary_lines,bounds))
        # A title alone does not turn a complete detail table into a cover.
        # A real cover with an independently printed payable total still takes precedence.
        if cov is not None and (not detailed_start or cov[1] is not None):
            close();active=dict(month=cov[0],cover=cov[1],rows=[],period=None,total=None,split=0,footer_total=foot[1] if foot else None,footer_seen=[foot[0]] if foot else [])
            active['month_evidence'],month_conflict=cover_month_evidence(tok,cov[0])
            active['scope']=f'NH:cover:{n}';active['cover_page']=n
            active['month_hint']=_cover_claims(tok)['hint'];active['month_conflict']=month_conflict
            active['month_evidence_contiguous']=bool(foot and foot[0]==1)
            active['date_footer_conflict']=bool(footer and (not foot or foot[0]!=1))
            active['last_evidence_page']=n
            if month_conflict:errors.append(f'{n}쪽: 인쇄 명세월/결제일의 원문 형식·판독 근거 또는 연월 상충 확인이 필요합니다.')
            if not any(('농협' in folded(t['s']) or 'NH' in folded(t['s']).upper()) for t in tok if t['y']<.17):errors.append(f'{n}쪽: 농협 표지 로고를 확인하지 못했습니다.')
            if cov[0]:
                if cov[0] in seen_months:errors.append(f'{n}쪽: 같은 청구월의 명세서가 두 번 나타났습니다. 카드·계좌별 원본을 분리하세요.')
                seen_months.add(cov[0])
            account=[]
            for t in tok:
                if '결제계좌' not in folded(t['s']):continue
                account+=re.findall(r'\d{2,}[＊*●•]{2,}\d{2,}',folded(t['s']))
            if len(account)==1:
                if seen_account is not None and seen_account!=account[0]:
                    errors.append(f'{n}쪽: 명세서 표지 사이에 결제계좌 표시가 다릅니다.')
                seen_account=account[0]
            out['excluded_pages'].append(dict(page=n,reason='표지(월·청구액 대조에 사용)'));continue
        if active is None and detailed_start:
            # Preserve actual detailed rows but do not certify a complete statement.
            # No implicit cover, month, page count, or billed total is constructed.
            active=dict(month=None,cover=None,rows=[],period=None,total=None,split=0,
                        footer_total=foot[1] if foot else None,footer_seen=[],
                        month_evidence={},scope=f'NH:detail:{n}',cover_page=n,
                        month_hint=None,month_conflict=False,month_evidence_contiguous=False,
                        last_evidence_page=n-1,provisional=True)
            errors.append(f'{n}쪽: 표지 없는 상세내역; 전체 명세서 범위 확인 필요')
        if active is None:
            errors.append(f'{n}쪽: 앞선 명세서 표지가 없습니다.');continue
        if not bounds and not appendix_only:
            errors.append(f'{n}쪽: 농협 상세 표 머리글/열 위치를 확인하지 못했습니다.')
            if appendix.present:errors.append(f'{n}쪽: 당월 거래표와 별도 할부가격 상세 범위 미확정')
            continue
        # All physical pages, including a proved separate installment-price
        # schedule, must still satisfy the printed page sequence.
        expected_foot=(len(active['footer_seen'])+1,active['footer_total'])
        contiguous=n==active['last_evidence_page']+1 and foot==expected_foot
        # A contradictory printed sequence breaks inherited date scope.
        # Direct full dates still remain readable even after the conflict.
        if footer and (not foot or (active['footer_total'] is not None and foot!=expected_foot)):
            active['date_footer_conflict']=True
        active['month_evidence_contiguous'] &= (contiguous and active['total'] is None)
        active['last_evidence_page']=n
        if foot and foot[1]==active['footer_total']:active['footer_seen'].append(foot[0])
        else:errors.append(f'{n}쪽: 인쇄된 쪽번호/전체 쪽수를 확인하지 못했습니다.')
        if appendix_only:
            if not contiguous or active['total'] is None or not active['rows']:
                errors.append(f'{n}쪽: 별도 할부가격 상세 앞의 당월 거래표 종료 또는 쪽 연속성 미확정')
            out['excluded_pages'].append(dict(page=n,reason='별도 할부가격 상세표(당월 거래 아님)'))
            continue
        if ambiguous:
            errors.append(f'{n}쪽: 당월 거래표와 별도 할부가격 상세 범위 미확정')
        if active['total'] is not None:
            errors.append(f'{n}쪽: 합계가 끝난 명세서 뒤에 추가 상세 페이지가 있습니다.')
        period=period_on_page(primary_tokens)
        direct_end_month=direct_period_end_month(primary_tokens)
        period_conflict=period_claim_conflict(primary_tokens)
        if period_conflict:
            active['date_period_conflict']=True
            errors.append(f'{n}쪽: 인쇄 이용기간 날짜 형식 또는 기간 상충 확인이 필요합니다.')
            active['month_evidence_contiguous']=False
        if period:
            if active['period'] and active['period']!=period:
                errors.append(f'{n}쪽: 상세 기간이 앞쪽과 다릅니다.')
                active['month_evidence_contiguous']=False
            active['period']=period
            stamp=tuple(period)
            previous=seen_period_scopes.get(stamp)
            if previous and previous[0]!=active['scope'] and (previous[1] is None or active['month'] is None):
                errors.append(f'{n}쪽: 청구월 없는 구간의 동일 이용기간 명세서 중복 확인이 필요합니다.')
            seen_period_scopes.setdefault(stamp,(active['scope'],active['month']))
            if active['month']:
                yd,md=map(int,active['month'].split('-'));ye,me,_=map(int,period[1].split('-'))
                if not 0 <= (yd-ye)*12+md-me <= 1 or period[0]>period[1]:
                    errors.append(f'{n}쪽: 표지 청구월과 상세 이용기간이 맞지 않습니다.')
                    active['month_evidence_contiguous']=False
            elif active['month_hint'] is not None:
                endmonth=int(period[1][5:7])
                if active['month_hint'] not in (endmonth,endmonth%12+1):
                    errors.append(f'{n}쪽: 표지 인쇄 월과 상세 이용기간이 상충합니다.')
                    active['month_evidence_contiguous']=False
        heads=_header_tokens(primary_tokens)
        hdr=max(t['bottom'] for t in heads)
        if any(t['y']>=.16 for t in heads):errors.append(f'{n}쪽: 상단에서 이동한 상세 표 머리글 검토 필요')
        found=0;done=False;info=[];end_table=appendix.start if appendix.present else .947
        for line in primary_lines:
            y=median(t['y'] for t in line)
            if y<=hdr or done or (appendix.present and y>=appendix.start):continue
            typ=summary(line);cells=generic(line,bounds)
            if typ:
                end_table=min(end_table,y-.006)
                pval,fval=amount(cells['principal']),amount(cells['fee'])
                if typ=='subtotal':
                    segment=active['rows'][active['split']:]
                    for key,nm,z in [('billed_principal','소계 원금',pval),('fee','소계 수수료',fval)]:
                        got=sum(r[key] for r in segment) if all(r[key] is not None for r in segment) else None
                        ck(f'{n}쪽 {nm}',z,got)
                    active['split']=len(active['rows'])
                else:
                    if active['total'] is not None:errors.append(f'{n}쪽 중복 합계')
                    active['total']=(pval,fval);done=True
                    if pg.get('image_path') and any(r.get('date') is None and r.get('type')=='할부' for r in active['rows']):
                        try:
                            from nh_refine import reread_printed_total
                            from ocr_worker import make_engine
                            if rereader is None:rereader=make_engine(1)
                            reads=reread_printed_total(pg,y,bounds,rereader)
                            if len(reads)==2:
                                active['total_direct']=[v is not None and amount(raw)==v and .85<=score<=1 for v,(raw,score) in zip((pval,fval),reads)]
                        except OCRFatalError:raise
                        except (ImportError,RuntimeError,ValueError,OSError,KeyError):pass

                continue
            if y>.947:continue
            if not cells['day'] and not (cells['merchant'] and (cells['original'] or cells['principal'])):
                if any(amount(cells[k]) is not None for k in ['original','principal','fee']):
                    errors.append(f'{n}쪽: 날짜 없는 금액행')
                continue
            required=('merchant','principal','fee')
            missing=[k for k in required if not cells[k]]
            if missing:errors.append(f'{n}쪽 {found+1}행: 상세 칸 누락')
            inst=None; instr=folded(cells['install'])
            if instr:
                # A stray closing parenthesis can be the tail of the previous 혜택 column;
                # it is safe to split only when both pieces are separately evidenced.
                if instr.startswith(')') and cells['benefit'].endswith(')'):instr=instr[1:]
                m=re.fullmatch(r'(\d{1,2})/(\d{1,2})',instr)
                if m and 0<int(m[2])<=int(m[1])<=99:inst=tuple(map(int,m.groups()))
                else:errors.append(f'{n}쪽 {found+1}행: 할부개월/회차 판독 실패')
            date_inst=inst or ((1,1) if instr else None)
            date_period=None if active.get('date_period_conflict') or active.get('date_footer_conflict') else active['period']
            day=date_in_statement(cells['day'],active['month'],date_period,date_inst)
            if not day:errors.append(f'{n}쪽 {found+1}행: 이용일 미확인')
            op,pr,fe=map(amount,[cells['original'],cells['principal'],cells['fee']])
            if op is None and not (not cells['original'] and '면제' in cells['merchant'] and (pr,fe)==(0,0)):
                errors.append(f'{n}쪽 {found+1}행: 이용금액 판독 실패')
            if pr is None or fe is None:errors.append(f'{n}쪽 {found+1}행: 원금/수수료 판독 실패')
            if not cells['merchant']:errors.append(f'{n}쪽 {found+1}행: 가맹점명 판독 실패')
            if not inst and not instr and op is not None and pr is not None and op!=pr and not ('면제' in cells['merchant'] or cells['benefit']):
                errors.append(f'{n}쪽 {found+1}행: 일시불 이용금액/원금 차이의 근거 없음')
            if inst and op is not None and pr is not None and (abs(pr)>abs(op) or (op*pr)<0):
                errors.append(f'{n}쪽 {found+1}행: 할부 이용금액과 당월 원금이 양립하지 않습니다.')
            neg=any(v is not None and v<0 for v in (op,pr)) or '취소' in cells['kind']
            row=dict(page=n,statement_month=active['month'],date=day,merchant=cells['merchant'],
                     original_amount=op,billed_principal=pr,fee=fe,billed_amount=pr+fe if pr is not None and fe is not None else None,
                     installment=f'{inst[0]}/{inst[1]}' if inst else None,installment_months=inst[0] if inst else None,
                     installment_round=inst[1] if inst else None,remaining=amount(cells['remaining']),
                     note=cells['benefit'] or None,cancel='취소' if neg else None,type='취소' if neg else '할부' if inst else '이용',card=None,
                     source=f'{n}쪽 {found+1}행',source_y=y,statement_scope=active['scope'])
            if active['month_evidence_contiguous']:
                row.update(active['month_evidence'])
            else:
                row.update(statement_month_basis=None,printed_statement_month=None,payment_month=None)
            row['usage_period_end_month']=direct_end_month
            row['field_issues']={};row['confirmed_blank_fields']=[]
            if active['month_conflict'] or period_conflict:
                issue(row,'statement_month','인쇄 명세월/결제일 또는 이용기간 표기 형식·근거 상충')
            if not day:
                parts=printed_date_parts(cells['day'])
                if (active.get('date_period_conflict') or active.get('date_footer_conflict')) and parts and parts[0] is None:
                    mmdd=f'{parts[1]:02}/{parts[2]:02}'
                    row['original_date']=mmdd
                    issue(row,'date',f'인쇄 이용기간 또는 쪽 연속성 충돌: 이용일 연도 미확정 (원문 {mmdd})')
                elif date_inst and parts and parts[0] is None:
                    # A normalized MM/DD is review evidence only, never a year candidate.
                    mmdd=f'{parts[1]:02}/{parts[2]:02}'
                    row['original_date']=mmdd
                    issue(row,'date',f'할부 원거래 연도 미확정 (원문 월일 {mmdd})')
                else:issue(row,'date','인쇄 이용일 또는 연도/이용기간 미확정')
            if not cells['merchant']:issue(row,'merchant','가맹점명 누락')
            for k,v in [('original_amount',op),('billed_principal',pr),('fee',fe)]:
                if v is None:issue(row,k,'원문 금액 누락 또는 숫자 형식 판독 불가')
            if instr and inst is None:
                issue(row,'installment_months','할부개월/회차 판독 실패')
                issue(row,'installment_round','할부개월/회차 판독 실패')
            if cells['remaining'] and row['remaining'] is None:issue(row,'remaining','결제 후 잔액 판독 실패')
            if not inst and not instr and op is not None and pr is not None and op!=pr and not ('면제' in cells['merchant'] or cells['benefit']):
                issue(row,'original_amount','일시불 이용액/원금 관계 불일치');issue(row,'billed_principal','일시불 이용액/원금 관계 불일치')
            if inst and op is not None and pr is not None and (abs(pr)>abs(op) or (op*pr)<0):
                issue(row,'original_amount','할부 이용액/원금 관계 불일치');issue(row,'billed_principal','할부 이용액/원금 관계 불일치')
            info.append((y,line[0],cells))
            out['rows'].append(row);active['rows'].append(row);found+=1
        if pg.get('image_path') and pg.get('source')!='verified_text_layer' and info:
            try:
                from ocr_worker import make_engine
                from nh_refine import measure
                if rereader is None:rereader=make_engine(1)
                extra=measure(pg,info,bounds,hdr,end_table,rereader)
                recent=out['rows'][-found:]
                ck(f'{n}쪽 인쇄 날짜행 수',extra['printed_rows'],len(recent),metric='rows',page=n)
                if len(extra['centers'])==len(info) and any(abs(y-v[0])>.0065 for y,v in zip(extra['centers'], info)):
                    errors.append(f'{n}쪽: 읽은 거래행과 인쇄 날짜행의 위치가 다릅니다.')
                if len(extra['readings'])!=len(recent):
                    errors.append(f'{n}쪽: 원본 재판독 행 수 불일치')
                    for r in recent:
                        for k in ('date','merchant','original_amount','billed_principal','fee'):issue(r,k,'재판독 행 대응 불확실')
                for idx,(r,e,(_,left,c)) in enumerate(zip(recent,extra['readings'],info),1):
                    first=c['merchant']
                    second,score=e.get('merchant',('',0))
                    third,third_score=e.get('third_merchant',('',0))
                    def compared(st):return folded(st).casefold()
                    a,b,t=map(compared,(first,second,third))
                    if a and a==b:pass
                    elif t and t==a:pass
                    elif t and t==b:r['merchant']=second
                    else:
                        errors.append(f'{n}쪽 {idx}행: 가맹점 재판독 결과 불일치');issue(r,'merchant','가맹점 재판독 불일치')
                    if max(float(left['score']),float(score),float(third_score))<.80:
                        errors.append(f'{n}쪽 {idx}행: 가맹점 문자 판독 점수 부족');issue(r,'merchant','가맹점 저신뢰')
                    d,ds=e.get('day',('',0))
                    # Compare printed components, not two calls to the same
                    # year-inference routine. A missing year cannot be confirmed
                    # by repeated month/day OCR, and unlike syntax is a mismatch.
                    printed=printed_date_parts(c['day'])
                    reread_printed=printed_date_parts(d)
                    if printed is None or reread_printed is None or printed!=reread_printed:
                        r['date']=None
                        errors.append(f'{n}쪽 {idx}행: 이용일 재판독 결과 불일치');issue(r,'date','이용일 재판독 불일치')
                    # Only the specific historical-installment year issue may be
                    # resolved as an accepted blank C cell. A mismatched source
                    # day or installment OCR is never eligible.
                    if (r.get('date') is None and r.get('type')=='할부'
                            and r.get('field_issues',{}).get('date')==[f'할부 원거래 연도 미확정 (원문 월일 {r.get("original_date")})']
                            and not active.get('date_period_conflict')
                            and not active.get('date_footer_conflict') and contiguous
                            and active.get('period') and ds>=.85):
                        from installment_date_evidence import evidence
                        inst2,inscore=e.get('install',('',0))
                        ins_tokens=[t for t in primary_tokens if bounds[4]<=t['x']<bounds[5] and abs(t['y']-info[idx-1][0])<=.004]
                        if len(ins_tokens)==1:
                            proof=evidence(dict(text=c['day'],score=left['score'],alt=dict(text=d,score=ds)),
                              dict(text=c['install'],score=ins_tokens[0]['score'],alt=dict(text=inst2,score=inscore)),
                              *active['period'],n,'pending',r['source'],first=r.get('installment_round')==1)
                            if proof:
                                msg=f'{n}쪽 {idx}행: 이용일 미확인'
                                first=r.get('installment_round')==1
                                dated=date_in_statement(c['day'],None,active['period'],None) if first else None
                                if errors.count(msg)==1 and (not first or dated):
                                    errors.remove(msg)
                                    r['field_issues'].pop('date')
                                    if first:
                                        r['date']=dated
                                        r['date_source']='printed_installment_period'
                                    r['installment_date_evidence']=proof
                                    r['period_start']=active['period'][0]
                                    r['period_end']=active['period'][1]
                                    r['period_end_source']='printed_installment_window'
                    for field,key in [('original','original_amount'),('principal','billed_principal'),('fee','fee')]:
                        reread,confidence=e.get(field,('',0))
                        # Blank original may be a documented waived charge; never infer a zero.
                        if r[key] is None and field=='original' and not c['original']:continue
                        if not reread or confidence<.75 or amount(reread)!=r[key]:
                            errors.append(f'{n}쪽 {idx}행: {field} 금액 독립 재판독 불일치/저신뢰')
                            reason='금액 재판독 누락' if not reread else '금액 재판독 숫자 형식 불가' if amount(reread) is None else '금액 재판독 저신뢰' if confidence<.75 else '금액 재판독 값 불일치'
                            issue(r,key,reason)
                            if field=='fee':
                                candidate,cs=e.get('fee_review_candidate',('',0))
                                value=amount(candidate)
                                if cs>=.85 and value is not None:
                                    issue(r,key,f'원본 수수료 재판독 참고 후보 {value}원 (미확정)')
            except OCRFatalError:raise
            except (ImportError,RuntimeError,ValueError,OSError,KeyError) as exc:
                errors.append(f'{n}쪽: 원본 인쇄행/가맹점 재판독을 완료하지 못했습니다.')
                for r in out['rows'][-found:]:
                    for k in ('date','merchant','original_amount','billed_principal','fee'):issue(r,k,'재판독 미완료')
        elif pg.get('source')=='ocr':
            errors.append(f'{n}쪽: 인쇄 원본 이미지가 없어 독립 재판독을 못했습니다.')
            if found:
                for r in out['rows'][-found:]:
                    for k in ('date','merchant','original_amount','billed_principal','fee'):issue(r,k,'원본 이미지 재판독 불가')
        if not found:errors.append(f'{n}쪽: 확인 가능한 상세행 없음')
        out['covered_pages'].append(n)
    close()
    if not out['rows']:errors.append('확인된 농협 상세내역 없음')
    return out
