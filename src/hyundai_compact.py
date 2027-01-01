"""Experimental Hyundai compact, unruled statement layout.

No fallback to the old ruled-layout parser. Visible header positions are required.
Unknown date/fee/summary cells remain missing, not zero. Diagnostic until the
compact format's independent field rereads and summary scope are validated.
"""
import re
from copy import deepcopy
from statistics import median
from card_table import page_tokens,cluster,start,check,error,tight,amount
from hyundai_parser import _date,printed_billing_evidence,resolve_billing_month,month_metadata,verified_periods,latest_monthday_before_statement_end

def _whole_header(pg):
    ts=page_tokens(pg)
    groups={}
    labels={'left':('이용일','이용카드'),'merchant':('이용가맹점',),
        'original':('이용금액',),'rate':('할부','적립/할인'),'benefit':('예상적립/할인',),
        'principal':('결제원금',),'right':('결제후잔액','수수료')}
    for key,parts in labels.items():
        hits=[z for z in ts if z['y']<.18 and all(v in tight(z['t']) for v in parts)]
        if len(hits)!=1:return None
        groups[key]=hits[0]
    ys=[z['y'] for z in groups.values()]
    if max(ys)-min(ys)>.012:return None
    if not all(groups[k]['x']<groups[n]['x'] for k,n in zip(('left','merchant','original','principal'),('merchant','original','principal','right'))):return None
    return groups

# Only the three printed grouped headings may be joined. This fallback is
# intentionally narrower than the legacy whole-token matcher: no fuzzy text,
# inferred role, adjacent-row merge or partial header is accepted.
_SPLIT_HEADERS = {
    'left': '이용일이용카드',
    'merchant': '이용가맹점',
    'original': '이용금액',
    'rate': '할부/회차적립/할인율(%)',
    'benefit': '예상적립/할인',
    'principal': '결제원금',
    'right': '결제후잔액수수료(이자)',
}

def _split_header(pg):
    ts=sorted((z for z in page_tokens(pg) if z['y']<.18),key=lambda z:z['x0'])
    groups={};used=set();merged=False
    for key,label in _SPLIT_HEADERS.items():
        hits=[]
        for i,a in enumerate(ts):
            if tight(a['t'])==label:
                hits.append((a,(i,)))
            if key not in ('left','rate','right'):continue
            for j,b in enumerate(ts[i+1:],i+1):
                gap=b['x0']-a['x1']
                if gap>.012:break
                if gap<0 or abs(a['y']-b['y'])>.004:continue
                if tight(a['t']+b['t'])!=label:continue
                # No third token may occupy the same-band intervening gap.
                if any(abs(t['y']-a['y'])<=.004 for t in ts[i+1:j]):continue
                y0,y1=min(a['y0'],b['y0']),max(a['y1'],b['y1'])
                hits.append((dict(t=a['t']+' '+b['t'],s=min(a['s'],b['s']),
                    x0=a['x0'],x1=b['x1'],y0=y0,y1=y1,
                    x=(a['x0']+b['x1'])/2,y=(y0+y1)/2),(i,j)))
        if len(hits)!=1:return None
        item,indices=hits[0]
        if used.intersection(indices):return None
        used.update(indices);groups[key]=item
        merged|=len(indices)>1
    ordered=list(groups.values())
    if not merged or max(z['y'] for z in ordered)-min(z['y'] for z in ordered)>.012:return None
    if not all(a['x1']<=b['x0']+1e-10 for a,b in zip(ordered,ordered[1:])):return None
    return groups

def header(pg):
    return _whole_header(pg) or _split_header(pg)

def match(doc):
    candidates=[header(p) for p in doc.get('pages',[])]
    # Any exact compact-specific grouped header is positive evidence. Mixed
    # documents must stay in diagnostic compact path and report unmatched pages,
    # never be silently pushed into the standard 11-column parser.
    return any(x is not None for x in candidates)

def _label(v):
    s=tight(v)
    if '소계' in s:return 'subtotal'
    if '합계' in s or '총계' in s:return 'total'
    return None

def _dateprefix(v):
    m=re.match(r'^\s*((?:20\d{2}[./-])?\d{1,2}[./-]\d{1,2})(?!\d)(.*)$',v)
    if not m:return None
    d=_date(m[1])
    return (d,m[2].strip()) if d else None

def _printed_mmdd_candidate(text):
    """Only display an unconfirmed two-digit month/day OCR candidate.

    Do not turn it into a transaction date or source verification. A malformed
    numeric suffix (including O/0 confusion) is not a candidate; the only
    tolerated trailing content is the separately grouped printed card role.
    """
    raw=str(text)
    if len(raw)>64 or any(ord(c)<32 for c in raw):return None
    m=re.fullmatch(r'\s*([0-9]{2}[./-][0-9]{2})\s*(?:(?:본인|가족)(?:\s*현대카드(?:M|\(구\)하이패(?:스)?)?)?)?\s*',raw)
    if not m or not _date(m[1]):return None
    return m[1]


def _read_integer(tokens):
    vals=[amount(z['t']) for z in tokens]
    return vals[0] if len(vals)==1 and vals[0] is not None else None

def parse(doc):
    r=start('HYUNDAI','현대카드 압축형 결제원금 상세표(시험)')
    verified=verified_periods(doc,r);used=set();fingerprints=set();money_reader={}
    for pg in doc.get('pages',[]):
        no=pg['page'];g=header(pg);tokens=page_tokens(pg)
        if not g:
            error(r,f'{no}쪽 압축형 머리글 확인 불가');continue
        baseline=median(z['y'] for z in g.values())
        evidence=printed_billing_evidence(pg,baseline)
        year=None;user_month=None
        if no in verified:
            used.add(no);user_month,year=verified[no]
        ym,period_source,period_error=resolve_billing_month(evidence,user_month)
        if period_error:error(r,f'{no}쪽 {period_error}')
        # Split boundaries derived from printed grouping; merged headings do not
        # identify the separate installment, balance and finance-charge cells.
        edge=lambda a,b:(g[a]['x1']+g[b]['x0'])/2
        xleft=edge('left','merchant');xorig=edge('merchant','original')
        xbenefit=edge('rate','benefit');xprincipal=edge('benefit','principal');xright=edge('principal','right')
        if not 0<xleft<xorig<xbenefit<xprincipal<xright<1:
            error(r,f'{no}쪽 압축형 열 경계 충돌');continue
        # Label anchors must be on the left, not a merchant called 합계.
        totals=[z for z in tokens if z['y']>baseline+.01 and z['x']<xleft and _label(z['t'])]
        terminal=[z for z in totals if _label(z['t'])=='total']
        if len(terminal)!=1:
            error(r,f'{no}쪽 독립 총합계 단독 확인 실패');end=1
        else:end=terminal[0]['y']
        date_tokens=[z for z in tokens if baseline+.008<z['y']<end-.004 and z['x']<xleft and _dateprefix(z['t'])]
        ys=cluster([z['y'] for z in date_tokens],.005)
        if not ys:error(r,f'{no}쪽 확정 거래행 없음');continue
        # Printed total verifies a page only when one explicit count and principal
        # coexist on its line; repeated subtotals are not exported as transactions.
        page_rows=[]
        for y in ys:
            z=[v for v in tokens if abs(v['y']-y)<.005]
            left=[v for v in z if v['x']<xleft and _dateprefix(v['t'])]
            if len(left)!=1:
                error(r,f'{no}쪽 거래일 중복/누락');continue
            dt,card=_dateprefix(left[0]['t'])
            source_date=dt
            date_source='printed' if dt and len(dt)==10 else None
            if dt and len(dt)==5 and year:
                dt=_date(dt,year)
                date_source='user' if dt else None
            attested_year_conflict=False
            if date_source=='user' and latest_monthday_before_statement_end(source_date,ym)!=dt:
                dt=None;date_source=None;attested_year_conflict=True
                error(r,f'{no}쪽 이용연도와 청구월 기준 최근 원문 월일 확인 필요')
            if dt and len(dt)==10 and ym and dt[:7]>ym:error(r,f'{no}쪽 이용일이 청구월 이후')
            merchant=' '.join(v['t'] for v in sorted(z,key=lambda t:t['x']) if xleft<=v['x']<xorig)
            original=_read_integer([v for v in z if g['original']['x0']-.015<=v['x']<=min(g['original']['x0']+.062,g['original']['x1']+.015)])
            principal=_read_integer([v for v in z if xprincipal<=v['x']<xright])
            benefit=_read_integer([v for v in z if xbenefit<=v['x']<xprincipal])
            if not merchant or original is None or principal is None:error(r,f'{no}쪽 원금/이용액/가맹점 미확인')
            if dt and len(dt)!=10:error(r,f'{no}쪽 원문 거래연도 미표기')
            field_issues={k:['압축형 원본 셀 독립 재판독 미완'] for k in ('date','merchant','original_amount','billed_principal','fee','billed_amount','benefit_amount','remaining','installment_months','installment_round','cancel','type')}
            if period_error:field_issues['statement_month']=[period_error]
            if date_source=='user' and dt:field_issues['date']=['사용자 연도 확인됨; 원문 날짜 셀 독립 판독 미확정']
            if attested_year_conflict:
                field_issues['date'].append('사용자 이용연도가 청구월 말일 이전 가장 최근 원문 월일과 불일치')
            if not dt or len(dt)!=10:
                raw_candidate=_printed_mmdd_candidate(left[0]['t'])
                reason='이용일 연도 미확정'
                if raw_candidate:
                    reason+=f'; 미확정 OCR 월일 후보: {raw_candidate} (원본 대조 필요)'
                field_issues['date'].append(reason)
            page_rows.append(dict(field_issues=field_issues,confirmed_blank_fields=[],source=f'{no}쪽 y={y:.5f}',source_y=y,page=no,date=dt,source_date=source_date,**month_metadata(ym,period_source),merchant=merchant,card=None,segment_start_page=no,date_source=date_source,period_source=period_source,note='이용카드 표기는 미검증'+(' / 거래연도: 사용자 직접 확인' if date_source=='user' else '')+(' / 청구월: 사용자 직접 확인' if period_source=='user' else ''),original_amount=original,billed_principal=principal,fee=None,billed_amount=None,benefit_amount=benefit,cancel=bool(original is not None and original<0),type='취소' if original is not None and original<0 else '이용'))
        # Recover *only* independently read monetary cells in a verified
        # physical purchase group. All other compact diagnostic flags stand.
        purchase_proof=None
        if pg.get('image_path'):
            from pipeline_errors import OCRFatalError
            from hyundai_compact_money import recover
            try:
                # No failed optional witness pass can leave partially
                # confirmed monetary fields or leaked scope identifiers.
                candidate_rows=deepcopy(page_rows);evidence_result={'checks':[]}
                purchase_proof=recover(pg,g,baseline,end,candidate_rows,evidence_result,money_reader)
                page_rows=candidate_rows
                for k,v in evidence_result.items():r.setdefault(k,[]).extend(v)
            except OCRFatalError:raise
            except Exception:
                error(r,f'{no}쪽 압축형 원본 금액 독립 확인 미완료')
        # A second source-pixel read may preserve the printed month/day for
        # review only. It never supplies a year or clears the date issue.
        if any(v.get('physical_row_id') for v in page_rows):
            from hyundai_printed_date import attach
            from hyundai_merchant import attach as attach_merchant, windows_rows
            from pipeline_errors import OCRFatalError
            try:
                windows = windows_rows(doc, pg, g, page_rows)
            except Exception:
                windows = {}  # Windows OCR evidence unavailable: retain blanks.
            try:
                attach(doc, pg, g, page_rows, money_reader, windows)
            except OCRFatalError:
                raise
            except Exception:
                pass  # Optional evidence unavailable: retain original blank.
            try:
                attach_merchant(g, page_rows, money_reader, windows)
            except OCRFatalError:
                raise
            except Exception:
                pass  # Windows OCR evidence unavailable: retain original blank.
        fp=tuple((v.get('date'),v.get('merchant'),v.get('original_amount'),v.get('billed_principal')) for v in page_rows)
        if fp in fingerprints:error(r,f'{no}쪽 거래 순서 전체 중복 확인 필요')
        fingerprints.add(fp)
        r['rows'].extend(page_rows);r['covered_pages'].append(no)
        if len(terminal)==1:
            y=terminal[0]['y'];z=[v for v in tokens if abs(v['y']-y)<.005]
            c=[int(m[1]) for v in z if v['x']<xorig for m in re.finditer(r'(\d+)건',tight(v['t']))]
            principal=_read_integer([v for v in z if xprincipal<=v['x']<xright])
            if purchase_proof:
                # Each monetary purchase segment has a separately scoped
                # recomputable metric. The final printed grand total excludes
                # the independently identified non-money M-point use rows;
                # never compare it to the unadjusted physical row count.
                if len(c)==1:
                    check(r,f'{no}쪽 인쇄 구매 총건수',c[0],purchase_proof['purchase_count'])
                else:error(r,f'{no}쪽 인쇄 구매 총건수 미확인')
                if purchase_proof.get('grand_amount_verified',True):
                    check(r,f'{no}쪽 인쇄 구매 총결제원금',principal,purchase_proof['purchase_principal'])
                else:
                    # Preserve only the separately verified purchase subtotal.
                    # An inconclusive printed grand value never becomes a
                    # passed check or a value inferred from the subtotal.
                    r['checks'].append(dict(name=f'{no}쪽 인쇄 구매 총결제원금 독립 재판독 미확정',
                                             expected=principal,actual=None,ok=False,printed_control_verified=False))
                    error(r,f'{no}쪽 인쇄 구매 총합계 금액 미확정 — 구매 소계 범위만 확인')
            else:
                if len(c)==1:
                    check(r,f'{no}쪽 인쇄 거래건수',c[0],len(page_rows),'rows',no)
                else:error(r,f'{no}쪽 인쇄 거래건수 미확인')
                if all(v['billed_principal'] is not None for v in page_rows):
                    check(r,f'{no}쪽 인쇄 결제원금',principal,sum(v['billed_principal'] for v in page_rows),'billed_principal',no)
                else:error(r,f'{no}쪽 인쇄 원금 미검산')
    if len(r['covered_pages'])!=len(doc.get('pages',[])):error(r,'압축형과 다른 서식 또는 미확인 페이지가 섞였습니다.')
    if set(verified)-used:error(r,'사용자 확인 구간의 시작 쪽 원문 불일치')
    # No unsupported assumption about omitted cells, month, duplicated monthly
    # blocks or whether a printed subtotal is cumulative; no normal output.
    error(r,'압축형 서식의 수수료/잔액·할부 분할, 요약 범위 및 이미지 독립 재판독 미검증')
    return r
