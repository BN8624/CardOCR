"""Experimental Hyundai compact, unruled statement layout.

No fallback to the old ruled-layout parser. Visible header positions are required.
Unknown date/fee/summary cells remain missing, not zero. Diagnostic until the
compact format's independent field rereads and summary scope are validated.
"""
import re
from statistics import median
from card_table import page_tokens,cluster,start,check,error,tight,amount
from hyundai_parser import _date,_top

def header(pg):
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

def _read_integer(tokens):
    vals=[amount(z['t']) for z in tokens]
    return vals[0] if len(vals)==1 and vals[0] is not None else None

def parse(doc):
    r=start('HYUNDAI','현대카드 압축형 결제원금 상세표(시험)')
    verified={};used=set();fingerprints=set()
    entries=doc.get('verified_segments',[])
    if not isinstance(entries,list):error(r,'사용자 확인 구간 형식 오류');entries=[]
    for v in entries:
        if not isinstance(v,dict):error(r,'사용자 확인 구간 형식 오류');continue
        no=v.get('start_page');ym=v.get('statement_month');yy=v.get('transaction_year')
        if not (type(no) is int and 1<=no<=len(doc.get('pages',[])) and isinstance(ym,str)
                and re.fullmatch(r'20\d{2}-(?:0[1-9]|1[0-2])',ym) and type(yy) is int and 1900<=yy<=2100 and v.get('attestation') is True):
            error(r,'사용자 확인 구간 형식 오류');continue
        if no in verified:error(r,'사용자 확인 구간 중복');continue
        verified[no]=(ym,yy)
    r['verified_segments']=[dict(start_page=k,statement_month=v[0],transaction_year=v[1],attestation=True) for k,v in sorted(verified.items())]
    for pg in doc.get('pages',[]):
        no=pg['page'];g=header(pg);tokens=page_tokens(pg)
        if not g:
            error(r,f'{no}쪽 압축형 머리글 확인 불가');continue
        _,_,ym=_top(pg);year=None;period_source='printed' if ym else None
        if no in verified:
            used.add(no);v,year=verified[no]
            if ym and ym!=v:error(r,f'{no}쪽 사용자 청구월과 원문 충돌')
            elif not ym:ym=v;period_source='user'
        baseline=median(z['y'] for z in g.values())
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
            date_source='printed' if dt and len(dt)==10 else None
            if dt and len(dt)==5 and year:
                dt=_date(dt,year)
                date_source='user' if dt else None
            if dt and len(dt)==10 and ym and dt[:7]>ym:error(r,f'{no}쪽 이용일이 청구월 이후')
            merchant=' '.join(v['t'] for v in sorted(z,key=lambda t:t['x']) if xleft<=v['x']<xorig)
            original=_read_integer([v for v in z if g['original']['x0']-.015<=v['x']<=min(g['original']['x0']+.062,g['original']['x1']+.015)])
            principal=_read_integer([v for v in z if xprincipal<=v['x']<xright])
            benefit=_read_integer([v for v in z if xbenefit<=v['x']<xprincipal])
            if not merchant or original is None or principal is None:error(r,f'{no}쪽 원금/이용액/가맹점 미확인')
            if dt and len(dt)!=10:error(r,f'{no}쪽 원문 거래연도 미표기')
            field_issues={k:['압축형 원본 셀 독립 재판독 미완'] for k in ('date','merchant','original_amount','billed_principal','fee','billed_amount','benefit_amount','remaining','installment_months','installment_round','cancel','type')}
            if not ym:field_issues['statement_month']=['원문 청구월 미확정']
            if date_source=='user' and dt:field_issues['date']=['사용자 연도 확인됨; 원문 날짜 셀 독립 판독 미확정']
            if period_source=='user':field_issues.pop('statement_month',None)
            if not dt or len(dt)!=10:field_issues['date'].append('이용일 연도 미확정')
            page_rows.append(dict(field_issues=field_issues,confirmed_blank_fields=[],source=f'{no}쪽 y={y:.5f}',page=no,date=dt,statement_month=ym,merchant=merchant,card=None,segment_start_page=no,date_source=date_source,period_source=period_source,note='이용카드 표기는 미검증'+(' / 거래연도: 사용자 직접 확인' if date_source=='user' else '')+(' / 청구월: 사용자 직접 확인' if period_source=='user' else ''),original_amount=original,billed_principal=principal,fee=None,billed_amount=None,benefit_amount=benefit,cancel=bool(original is not None and original<0),type='취소' if original is not None and original<0 else '이용'))
        fp=tuple((v.get('date'),v.get('merchant'),v.get('original_amount'),v.get('billed_principal')) for v in page_rows)
        if fp in fingerprints:error(r,f'{no}쪽 거래 순서 전체 중복 확인 필요')
        fingerprints.add(fp)
        r['rows'].extend(page_rows);r['covered_pages'].append(no)
        if len(terminal)==1:
            y=terminal[0]['y'];z=[v for v in tokens if abs(v['y']-y)<.005]
            c=[int(m[1]) for v in z if v['x']<xorig for m in re.finditer(r'(\d+)건',tight(v['t']))]
            principal=_read_integer([v for v in z if xprincipal<=v['x']<xright])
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
    error(r,'압축형 서식의 수수료/잔액·할부 분할, 요약 범위, 원문 청구월 및 이미지 독립 재판독 미검증')
    return r
