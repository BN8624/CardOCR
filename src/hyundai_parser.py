"""Local Hyundai Card processor for the ruled 11-column 결제 상세 내역 layout.

No guessed years, billing months, amounts, masked IDs or missing zeros.
Summary counts exclude negative cancellations and separate discount rows in this
layout; a mismatch blocks the normal workbook. Source rows are never de-duped
by transaction values. Unknown format/overlap causes failure, not suppression.
"""
from pipeline_errors import OCRFatalError
import re, unicodedata
from datetime import date
from collections import Counter
from statistics import median

def _text(s):
    return unicodedata.normalize('NFKC',str(s)).replace('−','-').replace('–','-').strip()

def _key(s):return re.sub(r'\s+','',_text(s))

def number(s):
    t=_key(s)
    if not re.fullmatch(r'[+-]?(?:0|[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d*)',t):return None
    return int(t.replace(',',''))

def _date(s,year=None):
    m=re.fullmatch(r'(?:(\d{4})[./-])?(\d{1,2})[./-](\d{1,2})',_key(s))
    if not m:return None
    try:
        d=date(int(m[1] or year or 2000),int(m[2]),int(m[3]))
        return d.isoformat() if m[1] or year else d.strftime('%m-%d')
    except (ValueError,TypeError):return None

def latest_monthday_before_statement_end(month_day, billing_month):
    """Return the most recent valid occurrence, never apply it as a guessed year."""
    from calendar import monthrange
    if not isinstance(month_day,str) or not re.fullmatch(r"[0-9]{2}-[0-9]{2}",month_day):
        return None
    if not isinstance(billing_month,str) or not re.fullmatch(r"(?:19[0-9]{2}|20[0-9]{2}|2100)-(?:0[1-9]|1[0-2])",billing_month):
        return None
    y,m=map(int,billing_month.split('-')); mm,dd=map(int,month_day.split('-'))
    if _date(month_day) != month_day:return None
    end=date(y,m,monthrange(y,m)[1])
    # Feb 29 is valid only in leap years; do not normalize to Feb 28.
    for candidate_year in range(y,1899,-1):
        try: candidate=date(candidate_year,mm,dd)
        except ValueError:continue
        if candidate<=end:return candidate.isoformat()
    return None


def _cells(c):
    p=' '.join(c.get('primary',[])); arr=c.get('secondary',[])
    s=' '.join(i[0] for i in arr); q=min((i[1] for i in arr),default=0)
    return p,s,q

def _v(c,kind,year=None):
    p,s,q=_cells(c)
    cv=(lambda x:_date(x,year)) if kind=='date' else number
    a,b=cv(p),cv(s);problem=None
    if a is not None and b is not None and a==b:return a,None
    if a is not None and b is not None:return None,'두 판독 불일치'
    if b is not None and q>=.90 and not p.strip():return b,"한 판독만 유효(페이지 판독 공란)"
    if b is not None and q>=.90:return b,'한 판독만 유효'
    if a is not None:
        # Distinguish decimal ambiguity from an integer read: only accept a
        # grouping-dot crop as a review candidate if primary read
        # contains that exact thousands-separated won integer, sign included; mark uncertainty.
        if kind!='date' and ',' in p and re.fullmatch(r'[+-]?\d{1,3}(?:\.\d{3})+',_key(s)) and _key(s).replace('.',',')==_key(p):return a,'셀 재판독 점 구분자 모호(정수 원문 미확정)'
        return a,'셀 재판독 미확인'
    if b is not None:return b,'셀 재판독 낮은 확신'
    return None,'판독 불가'

def _str(c):
    p,s,q=_cells(c)
    if p and s and _key(p)==_key(s):return s,''
    if not p and s and q>=.93:return s,'셀 재판독만 유효(페이지 판독 공란)'
    if s and q>=.87:return s,'두 문자열 불일치' if p else '낮은 문자 확신'
    return (p or s),'가맹점명 재확인 미완료'

def _fallback(pg):
    # Without a raster, anchor rows on the numeric columns and require matching
    # independently printed totals; one-pass tokens can only make a diagnostic.
    w=pg['width'];h=pg['height'];ts=pg['tokens']
    centers=(.126,.206,.333,.453,.510,.546,.589,.653,.730,.802,.875)
    xs=[round(w*(a+b)/2) for a,b in zip(centers,centers[1:])]
    groups=[]
    for t in ts:
        a,b,c,d=t['box'];x=(a+c)/2/w;y=(b+d)/2
        if not ((.095<x<.158 and _date(t['text'])) or (.69<x<.77 and number(t['text']) is not None)):continue
        if all(abs(y-v)>.011*h for v in groups):groups.append(y)
    groups.sort()
    if not groups:return []
    out=[]
    for i,y in enumerate(groups):
        lo=max(y-.045*h,(y+groups[i-1])/2 if i else 0)
        hi=min(y+.045*h,(y+groups[i+1])/2 if i+1<len(groups) else h)
        cs=[[] for _ in centers]
        for t in ts:
            a,b,c,d=t['box'];x=(a+c)/2;ty=(b+d)/2
            if .09*w<=x<=.914*w and lo<=ty<hi:
                j=sum(v<x for v in xs);cs[j].append((ty,x,t['text']))
        out.append(dict(page=pg['page'],y=int(lo),cells=[dict(primary=[k[2] for k in sorted(z)],secondary=[]) for z in cs]))
    return out

def _top(pg):
    ts=pg.get('tokens',[]); w,h=pg['width'],pg['height']
    alltext=_key(''.join(t['text'] for t in ts))
    title=any('결제상세내역' in _key(t['text']) for t in ts) or '결제상세내역' in alltext
    labels=[]
    for t in ts:
        if '총결제금액' in _key(t['text']):
            x0,y0,x1,y1=t['box']; ys=(y0+y1)/2
            near=[]
            for o in ts:
                a,b,c,d=o['box'];x=(a+c)/2
                val=number(o['text'])
                if x>x1 and x<w*.56 and abs((b+d)/2-ys)<max((y1-y0)*.7,h*.006) and val is not None:near.append(val)
            if len(near)==1:labels.append(near[0])
    month,_=printed_billing_month(pg)
    return title,labels[0] if len(labels)==1 else None,month


_MONTH_LABEL=re.compile(r'^(?:명세월|청구년월|청구연월|청구월)([:：]?)(.*)$')
_MONTH_TITLE=re.compile(r'^(?:현대카드)?(.*?)(?:이용대금)?(?:명세서|청구서)$')
_FULL_MONTH=re.compile(r'(\d{4})(?:년|[./-])(\d{1,2})월?')
_PARTIAL_MONTH=re.compile(r'(\d{1,2})월?')

def _month_value(value):
    m=_FULL_MONTH.fullmatch(value)
    if m:
        yy,mm=map(int,m.groups())
        if 1900<=yy<=2100 and 1<=mm<=12:return f'{yy:04d}-{mm:02d}',mm
        return None,None
    m=_PARTIAL_MONTH.fullmatch(value)
    if m and 1<=int(m[1])<=12:return None,int(m[1])
    return None,None

def printed_billing_evidence(pg,header_y=None):
    """Read only explicit billing labels in the header area.

    An absent label and a genuinely month-only title are optional. A malformed,
    low-confidence, unreadable labeled value or contradictory claims are not
    absence and must never be repaired by a caller-supplied month.
    """
    w,h=pg['width'],pg['height'];ts=pg.get('tokens',[])
    if header_y is None:
        heads=[(t['box'][1]+t['box'][3])/2/h for t in ts
               if '이용일' in _key(t['text']) and .05<(t['box'][0]+t['box'][2])/2/w<.23
               and (t['box'][1]+t['box'][3])/2/h<.65]
        header_y=min(heads,default=.15)
    top=[t for t in ts if (t['box'][1]+t['box'][3])/2/h < header_y-.002]
    claims=set();months=set();invalid=False
    def accept(value,score):
        nonlocal invalid
        full,mm=_month_value(value)
        if mm is None or type(score) not in (int,float) or not .8<=score<=1:
            invalid=True;return
        months.add(mm)
        if full:claims.add(full)
    def adjacent(t,side):
        x,y,X,Y=t['box'];cy=(y+Y)/2
        near=[]
        for q in top:
            if q is t:continue
            a,b,c,d=q['box']
            dx=a-X if side=='right' else x-c
            if 0<=dx<=.20*w and abs((b+d)/2-cy)<=max(.006*h,.7*(Y-y)):
                near.append((dx,q))
        return [q for _,q in sorted(near,key=lambda z:z[0])]
    for t in top:
        v=_key(t['text']);score=t.get('score',0)
        m=_MONTH_LABEL.fullmatch(v)
        if m:
            sep,val=m.groups()
            if not sep and val and not (val[0].isdigit() or re.match(r'[Oo]\d',val)):
                # "청구월별 상세" is a heading, not a printed monthly value.
                continue
            if val:
                accept(val,score)
            else:
                # OCR commonly separates a printed label from its value.
                # Read the nearest same-line field, never skip a malformed
                # first value in order to borrow a later unrelated month.
                nearby=adjacent(t,'right')
                if not nearby:invalid=True
                else:
                    first=nearby[0]['box'][0]
                    for q in nearby:
                        if q['box'][0]-first > .005*w:break
                        qs=q.get('score',0)
                        accept(_key(q['text']),min(score,qs) if type(score) in (int,float) and type(qs) in (int,float) else 0)
            continue
        m=_MONTH_TITLE.fullmatch(v)
        if not m or not m[1]:continue
        val=m[1]
        # Unlabeled business names or ordinary headings aren't month evidence.
        # Only a title starting in a numeric-looking year/month is considered.
        if not (val[0].isdigit() or re.match(r'[0Oo]\d',val)):continue
        full,mm=_month_value(val)
        if mm is not None and full is None and val.endswith('월'):
            years=[q for q in adjacent(t,'left') if re.fullmatch(r'\d{4}년?',_key(q['text']))]
            if years:
                for q in years:accept(_key(q['text']).rstrip('년')+'년'+val,min(score,q.get('score',0)))
                continue
        accept(val,score)
    if invalid:return None,'invalid',None
    if len(claims)>1 or len(months)>1:return None,'conflict',None
    if claims:return next(iter(claims)),'printed',next(iter(months))
    if months:return None,'partial',next(iter(months))
    return None,'absent',None

def printed_billing_month(pg,header_y=None):
    ym,state,_=printed_billing_evidence(pg,header_y)
    return ym,state

def resolve_billing_month(evidence,supplied=None):
    month,state,month_number=evidence
    source='printed' if state=='printed' else None
    reason='원문 청구월 증거 형식/상충 확인 필요' if state in ('conflict','invalid') else None
    if supplied is not None and not reason:
        if month and month!=supplied or month_number is not None and month_number!=int(supplied[-2:]):
            reason='사용자 청구월과 원문 청구월 충돌'
        elif state in ('absent','partial'):
            month=supplied;source='user'
    return month,source,reason

def verified_periods(doc,r):
    """Shared legacy/compact/billing attestation syntax validation."""
    verified={};entries=doc.get('verified_segments',[])
    if not isinstance(entries,list):r['errors'].append('사용자 확인 구간 형식 오류');entries=[]
    for entry in entries:
        if not isinstance(entry,dict):r['errors'].append('사용자 확인 구간 형식 오류');continue
        start=entry.get('start_page');month=entry.get('statement_month');year=entry.get('transaction_year')
        if not (type(start) is int and 1<=start<=len(doc.get('pages',[])) and isinstance(month,str)
            and re.fullmatch(r'(?:19\d{2}|20\d{2}|2100)-(?:0[1-9]|1[0-2])',month) and (year is None or type(year) is int and 1900<=year<=2100)
            and entry.get('attestation') is True):
            r['errors'].append('사용자 확인 구간의 월·연도·직접 확인 표시가 유효하지 않습니다.');continue
        if start in verified:r['errors'].append('사용자 확인 구간의 시작 쪽이 중복됩니다.');continue
        verified[start]=(month,year)
    r['verified_segments']=[dict(start_page=k,statement_month=v[0],transaction_year=v[1],attestation=True) for k,v in sorted(verified.items())]
    return verified

def month_metadata(month,source):
    return dict(statement_month=month,
                statement_month_basis={'printed':'printed_statement','user':'user_attested'}.get(source) if month else None,
                printed_statement_month=month if source=='printed' else None)


def _page_number(pg):
    # Only explicit printed page counters; do not mistake transaction fractions
    # (installments) for page numbering. Absence is distinct from a broken sequence.
    hits=[]
    for t in pg.get('tokens',[]):
        x,y,X,Y=t['box']
        if y<pg['height']*.90 and Y>pg['height']*.10:continue
        s=_key(t['text'])
        m=re.fullmatch(r'(?:\[(\d{1,3})/(\d{1,3})\](?:PAGE)?|(?:페이지|쪽)(\d{1,3})/(\d{1,3})|(\d{1,3})/(\d{1,3})쪽)',s,re.I)
        if m:
            pair=next(((a,b) for a,b in zip(m.groups()[::2],m.groups()[1::2]) if a and b),None)
            if pair:
                a,b=map(int,pair)
                if 1<=a<=b<=999:hits.append((a,b))
    return hits[0] if len(hits)==1 else None

def _header_order(pg):
    w,h=pg['width'],pg['height']
    groups=[[],[],[],[]]
    for t in pg.get('tokens',[]):
        a,b,c,d=t['box'];x=(a+c)/2/w;y=(b+d)/2/h;k=_key(t['text'])
        if y>.6:continue
        for j,(mask,lo,hi) in enumerate((('이용일',.05,.23),('가맹점',.22,.49),('결제',.61,.79),('수수료',.78,.97))):
            if mask in k and lo<x<hi:groups[j].append((x,y))
    return all(groups) and any(max(ts)-min(ts)<.065 for ts in __import__('itertools').product(*[[v[1] for v in g] for g in groups]))

def parse(doc):
    r={'issuer':'HYUNDAI','layout':'현대카드 11열 결제상세/결제 후 잔액/수수료','rows':[],'checks':[],'warnings':[],'errors':[],'covered_pages':[],'excluded_pages':[]}
    errs=r['errors'];warn=r['warnings'];rows=r['rows']; seg=None; noseg=0; seen_pages=set()
    issues=Counter(); printed=[]; verified=verified_periods(doc,r);used=set()
    if 'year' in doc or 'transaction_year' in doc:
        errs.append('구간별 직접 확인 없이 전체 연도를 지정할 수 없습니다.')
    en=None; segment_totals=[]; segment_fingerprints=set()
    def bad(page,why):issues[(page,why)]+=1
    def check(label,e,a,metric=None,scope=None):
        ch=dict(name=label,expected=e,actual=a,ok=e is not None and a is not None and e==a)
        if metric:ch['metric']=metric
        if scope and metric:ch['statement_scope']=scope
        r['checks'].append(ch)
        if e is None or a is None:errs.append(label+': 검산값 미확인')
        elif e!=a:errs.append(label+': 원본과 불일치')
    def closed(pg,entry):
        nonlocal seg
        n=seg['n'];subset=rows[seg['start']:]
        # Attested year cannot resolve mixed-year rows or a year-boundary span.
        printed_years={z['date'][:4] for z in subset if z.get('date_source')=='printed' and z.get('date')}
        months={z.get('source_date','')[:2] if len(z.get('source_date') or '')==5 else
                (z.get('source_date') or '')[5:7] for z in subset}
        # A statement-month boundary can fall in any month, not only January.
        # Only source dates with no year contribute to this additional veto.
        partial_months={int(z['source_date'][:2]) for z in subset
                        if len(z.get('source_date') or '')==5}
        billing_month=int(seg['month'][-2:]) if seg.get('month') else seg.get('month_number')
        crosses_billing_month=(billing_month is not None
                              and any(m>billing_month for m in partial_months)
                              and any(m<=billing_month for m in partial_months))
        if (seg.get('year') and (printed_years-{str(seg['year'])} or {'12','01'}<=months
                                or crosses_billing_month)):
            for z in subset:
                if z.get('date_source')=='user':
                    z['date']=None;z['date_source']=None
                    z['note']=' / '.join(x for x in (z.get('note') or '').split(' / ') if x!='거래연도: 사용자 직접 확인')
                    z.setdefault('field_issues',{}).setdefault('date',[]).append('혼합 연도 또는 연말 경계: 일괄 이용연도 사용 금지')
                    errs.append(f"{z['page']}: 혼합 연도 거래일의 원문 확인 필요")
        # The attested year is not automatically corrected if it is stale.
        # Complete printed dates retain their own provenance, even if historical.
        for z in subset:
            if z.get('date_source')!='user':continue
            expected=latest_monthday_before_statement_end(z.get('source_date'),seg.get('month'))
            if expected is None or z.get('date')!=expected:
                z['date']=None;z['date_source']=None
                z['note']=' / '.join(x for x in (z.get('note') or '').split(' / ') if x!='거래연도: 사용자 직접 확인')
                z.setdefault('field_issues',{}).setdefault('date',[]).append('사용자 이용연도가 청구월 말일 이전 가장 최근 원문 월일과 불일치')
                errs.append(f"{z['page']}쪽: 이용연도와 청구월 기준 최근 원문 월일 확인 필요")
        if not subset:errs.append(f'구간 {n}: 상세 거래행 없음')
        label,ct,bill,fee=entry
        segment_totals.append((bill,fee,seg['top']))
        fp=(bill,fee,tuple((z.get('source_date'),_key(z.get('merchant','')),z.get('original_amount'),z.get('billed_principal')) for z in subset))
        if fp in segment_fingerprints:errs.append(f'구간 {n}: 앞선 구간과 제목·합계·전체 거래 순서가 같아 중복 여부 확인 필요. 행을 자동 삭제하지 않았습니다.')
        segment_fingerprints.add(fp)
        def summ(k):
            vals=[z.get(k) for z in subset];return sum(vals) if all(x is not None for x in vals) else None
        cnt=None
        if all(z.get('original_amount') is not None and z.get('benefit_amount') is not None for z in subset):
            cnt=len(subset)-sum((z['original_amount']<0 or (z['original_amount']==0 and z['benefit_amount']<0 and z.get('billed_principal')==0)) for z in subset)
        check(f'구간 {n} 총합계 건수(음수취소·할인 상세 제외)',ct,cnt)
        check(f'구간 {n} 상세 결제금액',bill,summ('billed_principal'),'billed_principal',seg['scope'])
        check(f'구간 {n} 수수료·이자',fee,summ('fee'),'fee',seg['scope'])
        check(f'구간 {n} 상단 총결제금액',seg['top'],summ('billed_amount'),'billed_amount',seg['scope'])
        seg=None

    for pg in doc.get('pages',[]):
        pp=pg['page']; title,top,_=_top(pg);evidence=printed_billing_evidence(pg);sm,month_state,month_number=evidence
        if pp in seen_pages:errs.append(f'{pp}쪽: 중복 페이지 번호');continue
        seen_pages.add(pp)
        marker=_page_number(pg)
        if marker:printed.append((pp,marker))
        if title:
            ht=_key(''.join(t['text'] for t in pg.get('tokens',[]) if t['box'][1]<pg['height']*.6))
            if any(s not in ht for s in ('이용일','가맹점','수수료','결제')) or not _header_order(pg):
                bad(pp,'결제상세표의 필수 열 제목 불완전')
            if seg is not None:errs.append(f'{pp}쪽: 이전 구간 총합계 누락 또는 중복 구간')
            noseg+=1
            supplied=verified.get(pp);year=None;user_month=None
            if supplied:used.add(pp);user_month,year=supplied
            sm,period_source,period_error=resolve_billing_month(evidence,user_month)
            if period_error:errs.append(f'{pp}쪽: {period_error}')
            seg={'n':noseg,'start':len(rows),'top':top,'month':sm,'month_number':month_number,
                 'year':year,'start_page':pp,'scope':f'HYUNDAI:segment:{pp}',
                 'period_source':period_source,'period_error':period_error}
        elif seg is not None:
            prior_month=seg['month']
            prior_number=int(prior_month[-2:]) if prior_month else seg.get('month_number')
            conflict=(month_state in ('invalid','conflict')
                      or (sm and prior_month and sm!=prior_month)
                      or (month_number is not None and prior_number is not None and month_number!=prior_number))
            if conflict:
                seg['period_error']='원문 구간 청구월 증거 형식/상충 확인 필요'
                errs.append(f"{pp}쪽: {seg['period_error']}")
                for row in rows[seg['start']:]:
                    row.setdefault('field_issues',{}).setdefault('statement_month',[]).append(seg['period_error'])
            elif not seg['period_error']:
                if month_number is not None:seg['month_number']=month_number
                # A continuation's explicit label can prove a previously
                # omitted month in the same still-open, physically delimited
                # statement. It never replaces a conflicting printed/user value.
                if sm and (prior_month is None or seg['period_source']=='user'):
                    seg['month']=sm;seg['period_source']='printed'
                    for row in rows[seg['start']:]:
                        row.update(month_metadata(sm,'printed'));row['period_source']='printed'
                        note=row.get('note','')
                        row['note']=' / '.join(x for x in note.split(' / ') if x!='청구월: 사용자 직접 확인')
                        dt=row.get('date')
                        if dt and len(dt)==10 and dt[:7]>sm:
                            row.setdefault('field_issues',{}).setdefault('date',[]).append('청구월 이후 거래일')
                            bad(row['page'],'거래일이 청구월 이후')
                            if row.get('date_source')=='user':
                                row.setdefault('field_issues',{}).setdefault('statement_month',[]).append('사용자 제공 연도와 청구월 충돌')
                                bad(row['page'],'사용자 제공 연도와 청구월 충돌')
        if seg is None:
            errs.append(f'{pp}쪽: 독립 결제상세 제목 또는 연속 구간을 확인할 수 없음');continue
        try:
            if '_grid_rows' in pg: bands=pg['_grid_rows'] # in-process input for independent unit tests and audit
            elif pg.get('image_path'):
                from hyundai_grid import extract
                if en is None:
                    from ocr_worker import make_engine
                    en=make_engine(2)
                bands=extract(pg,en)
            else:bands=_fallback(pg);bad(pp,'이미지 셀 재판독 불가')
        except OCRFatalError:raise
        except Exception as e:
            bands=[];bad(pp,'셀 2차 판독 실패: '+type(e).__name__)
        if not bands:errs.append(f'{pp}쪽: 11열 격자 미확인');continue
        for b in bands:
            if seg is None:bad(pp,'총합계 뒤 미분류 표행');continue
            c=b['cells']; ym=seg['month']
            if len(c)!=11:bad(pp,'열 개수 불일치');continue
            merchant,mproblem=_str(c[2]); p,s,_=_cells(c[2]); labels=[_key(s),_key(p)]
            # Summary rows have no date/card cell. A merchant containing 합계
            # or 소계 in a dated row is still a transaction.
            raw_dt_primary,raw_dt_secondary,_=_cells(c[0])
            primary_date,secondary_date=_date(raw_dt_primary),_date(raw_dt_secondary)
            original_date=primary_date or secondary_date
            date_shape_conflict=bool(primary_date and secondary_date and primary_date!=secondary_date)
            year=seg.get('year')
            # Explicitly attested year applies only to dates lacking a printed year.
            # Never infer a year from the billing month.
            dt,dprob=_v(c[0],'date',year); rawdate=''.join(_cells(c[0])[:2]).strip()
            summary=next((v for v in labels if re.search(r'(?:소계|총합계)\d+건',v)),None)
            if not dt and not rawdate and summary:
                if '총합계' in summary:
                    ct=int(re.search(r'총합계(\d+)건',summary)[1])
                    bv,bp=_v(c[8],'number');fv,fp=_v(c[10],'number')
                    if bp or fp:bad(pp,'총합계 셀 이중 판독 미확인')
                    closed(pg,(summary,ct,bv,fv))
                continue
            if not dt and not rawdate:
                bad(pp,'날짜 없는 미분류 표행');continue
            field_issues={}
            confirmed_blank_fields=[]
            def mark(field,reason):
                field_issues.setdefault(field,[]).append(reason)
            if date_shape_conflict:
                dt=None
                mark('date','원문 이용일 재판독 형식 불일치: 연도 입력으로 확정 금지')
            if dprob:bad(pp,'거래일 '+dprob);mark('date',dprob)
            if not dt or len(dt)!=10:mark('date','원문 거래연도 또는 이용일 미확정')
            if seg.get('period_error'):mark('statement_month',seg['period_error'])
            date_source='printed' if original_date and len(original_date)==10 else None
            if year and original_date and len(original_date)==5 and dt and len(dt)==10:date_source='user'
            if dt and len(dt)==10 and ym and dt[:7]>ym:bad(pp,'거래일이 청구월 이후');mark('date','청구월 이후 거래일')
            if date_source=='user' and dt and ym and dt[:7]>ym:bad(pp,'사용자 제공 연도와 청구월 충돌');mark('statement_month','사용자 제공 연도와 청구월 충돌')
            if mproblem:bad(pp,'가맹점명 '+mproblem);mark('merchant',mproblem)
            vals={}
            for idx,name,ko in [(3,'original_amount','이용금액'),(4,'installment_months','할부'),(5,'installment_round','회차'),(7,'benefit_amount','예상적립/할인'),(8,'billed_principal','결제금액'),(9,'remaining','결제 후 잔액'),(10,'fee','수수료')]:
                val,prob=_v(c[idx],'number');vals[name]=val
                if prob:bad(pp,ko+' '+prob);mark(name,prob)
            if not merchant:mark('merchant','가맹점명 미확정')
            if date_source=='user':
                term,step=vals.get('installment_months'),vals.get('installment_round')
                if (any(k in field_issues for k in ('installment_months','installment_round'))
                        or not (term==0 and step==0 or type(term) is int and 1<=term<=99 and step==1)):
                    dt=None;date_source=None
                    mark('date','과거 할부 또는 회차 불명: 일괄 이용연도 사용 금지')
            if date_source=='user' and latest_monthday_before_statement_end(original_date,ym)!=dt:
                dt=None;date_source=None
                mark('date','사용자 이용연도가 청구월 말일 이전 가장 최근 원문 월일과 불일치')
                bad(pp,'이용연도와 청구월 기준 최근 원문 월일 확인 필요')
            for name in ('original_amount','billed_principal','fee'):
                if vals[name] is None and name not in field_issues:mark(name,'필수 금액 미확정')
            if any(k in field_issues for k in ('billed_principal','fee')):mark('billed_amount','원금 또는 수수료 미확정')
            if any(k in field_issues for k in ('original_amount','benefit_amount','installment_months','merchant')):
                mark('type','거래 구분의 원문 근거 미확정')
            if 'original_amount' in field_issues:mark('cancel','이용금액 부호 미확정')
            orig=vals['original_amount'];bill=vals['billed_principal'];fee=vals['fee']; benefit=vals['benefit_amount']
            kind=('취소' if orig is not None and orig<0 else '할인' if orig==0 and benefit is not None and benefit<0 else '연회비' if '연회비' in _key(merchant) else '할부' if vals['installment_months'] else '일반')
            product,_=_str(c[1])
            # Preserve the printed product label without turning it into a card
            # number. Mask long numeric sequences if a future label contains one.
            product=re.sub(r'(?<!\d)\d(?:[ -]?\d){11,18}(?!\d)','[카드번호 생략]',product)
            rate=_cells(c[6])[1] or _cells(c[6])[0]
            notes=['이용카드: '+product] if product else []
            if seg['period_source']=='user':notes.append('청구월: 사용자 직접 확인')
            if date_source=='user':notes.append('거래연도: 사용자 직접 확인')
            if rate and re.fullmatch(r'[+-]?\d+(?:\.\d+)?',_key(rate)):notes.append('적립/할인율: '+_key(rate)+'%')
            rows.append(dict(**vals,field_issues=field_issues,confirmed_blank_fields=confirmed_blank_fields,page=pp,statement_scope=seg['scope'],**month_metadata(ym,seg['period_source']),date=dt,merchant=merchant,card=None,card_product=product,note=' / '.join(notes),installment=str(vals['installment_months']) if vals['installment_months'] else None,source_date=original_date,segment_start_page=seg['start_page'],period_source=seg['period_source'],date_source=date_source,type=kind,cancel=kind=='취소',benefit_type='할인' if benefit is not None and benefit<0 else '적립',billed_amount=bill+fee if bill is not None and fee is not None else None,source=f"{pp}쪽 y={b['y']}",source_y=b['y']))
        r['covered_pages'].append(pp)
    # Counters may restart at a new statement segment. A jump within a
    # segment, missing final page, or ambiguous counter must not be accepted.
    if set(verified)-used:errs.append('사용자 확인 구간의 시작 쪽이 원문 구간 제목과 일치하지 않습니다.')
    if printed:
        seq=[];total=None
        for pp,(a,b) in printed:
            if a==1 and seq:
                if seq!=list(range(1,(total or 0)+1)):errs.append('인쇄 쪽번호 누락 또는 순서 오류')
                seq=[];total=None
            if total is not None and b!=total:errs.append(f'{pp}쪽: 인쇄 전체 쪽수 불일치')
            total=b;seq.append(a)
        if seq!=list(range(1,(total or 0)+1)):errs.append('인쇄 쪽번호 누락 또는 순서 오류')
        if len(printed)!=len(doc.get('pages',[])):errs.append('인쇄 쪽번호가 없는 상세 페이지가 있습니다.')
    if seg:errs.append(f"구간 {seg['n']}: 종결 총합계 미확인")
    if any(z['date'] and len(z['date'])==5 for z in rows):errs.append('거래일 연도 미표기: MM-DD 유지. 현재연도·파일명으로 추정하지 않았습니다.')
    for (p,why),n in sorted(issues.items()):errs.append(f'{p}쪽 {why}: {n}행')
    if not rows:errs.append('추출된 상세 행 없음')
    elif len(segment_totals)==noseg and noseg:
        for i,name in enumerate(('billed_principal','fee','billed_amount')):
            expect=[x[i] for x in segment_totals];act=[z[name] for z in rows]
            if all(x is not None for x in expect) and all(x is not None for x in act):
                check('전체 원본 구간 합산: '+{'billed_principal':'결제금액','fee':'수수료','billed_amount':'총 청구액'}[name],sum(expect),sum(act),name)
    if rows:warn.append('가맹점명 정확도는 금액 검산과 별개이며 공백·문자까지 완전히 보장하지 않습니다.')
    return r
