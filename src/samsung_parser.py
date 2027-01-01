"""Samsung Korean fax-style statement. Only explicit evidence can confirm output."""
from pipeline_errors import OCRFatalError
import re
import unicodedata
from datetime import date,timedelta
from collections import Counter
from difflib import SequenceMatcher


def fold(x):return ''.join(unicodedata.normalize('NFKC',str(x)).split())
def word(r,key):
    cell=r.get(key) or {}
    return cell.get('text','').strip()

def card_identity(s):
    # A whole-page OCR box can include an underscore from the printed rule.
    # Ignore its edge-only decoration solely for the known owner + suffix form;
    # never normalize distinct owner letters or digits.
    v=fold(s)
    m=re.fullmatch(r'_*(본인|가족)([0-9]{2,4})_*',v)
    return ''.join(m.groups()) if m else v

def cash(s):
    s=fold(s).replace('−','-').replace('–','-')
    # KRW form has no decimal column. A period is accepted strictly as a 3-digit grouping separator.
    if not re.fullmatch(r'[+-]?(?:0|[1-9]\d*|[1-9]\d{0,2}(?:[.,]\d{3})+)',s):return None
    return int(s.replace(',','').replace('.',''))

def period_of(page,grid):
    # Only year/month/day explicitly printed in the first pair of dates in the usage-period heading.
    date_rx=r'((?:19|20)\d\d)년(\d{1,2})[가-힣](\d{1,2})일'
    sources=[word(grid['meta'],'period')]
    sources+=[t['text'] for t in page.get('tokens',[]) if t['box'][1]<.13*page['height'] and ('이용기간' in fold(t['text']) or len(re.findall(r'20\d\d년',fold(t['text'])))>=3)]
    found=[];ends=[];invalid_claim=False
    for s in sources:
        # Stop before the second (cash-advance) range, which can be a different month.
        ss=fold(s).lstrip('[（(')
        ss=re.split(r'[\[【(](?=[가-힣])',ss,maxsplit=1)[0]
        parts=re.split(r'[-～~–]',ss,maxsplit=1)
        if len(parts)!=2:continue
        m=re.search(date_rx,parts[1]); fm=re.search(date_rx,parts[0])
        if not m:continue
        try:b=date(*map(int,m.groups()))
        except ValueError:invalid_claim=True;continue
        ends.append(b)
        if fm:
            try:a=date(*map(int,fm.groups()))
            except ValueError:invalid_claim=True;continue
            if timedelta(days=25)<=b-a<=timedelta(days=35):found.append((a,b))
            else:invalid_claim=True
    if invalid_claim or len(set(ends))!=1 or len(set(found))>1:return None
    return found[0] if found else (None,ends[0])

def printed_month_evidence(page):
    """Explicit labelled header OCR only; never infer statement/payment month
    from the usage interval, transaction, neighboring page or a bare date.
    Date labels require a complete valid date, month labels a complete year/month.
    Multiple conflicting labels are not resolved by score or usage-period month.
    No labelled value is optional; an explicit but malformed or unconfirmed
    value is a document error, not equivalent to an absent month.
    """
    result={'printed_statement_month':None,'payment_month':None}
    labels={
        'printed_statement_month': ('청구연월','청구년월','청구월','명세연월','명세년월','명세월'),
        'payment_month': ('결제연월','결제년월','결제월','납부연월','납부년월','납부월','결제일','납부일'),
    }
    year_month=r'((?:19|20)\d{2})(?:년(\d{1,2})월|[.\-/](\d{1,2}))'
    full_date=r'((?:19|20)\d{2})(?:년(\d{1,2})월(\d{1,2})일|[.\-/](\d{1,2})[.\-/](\d{1,2}))'
    warnings=[];conflicts=[]
    for field,names in labels.items():
        observed=[];missing=False
        for t in page.get('tokens',[]):
            box=t.get('box',[])
            if len(box)!=4 or not 0<=box[1]<box[3]<=page['height']*.16:continue
            original=unicodedata.normalize('NFKC',str(t.get('text',''))).strip()
            text=fold(original)
            # Prefer exact longest label. A standalone heading (or a
            # compound title such as 청구월별/결제일정) is not a labelled
            # value. If OCR actually supplied a value after a delimiter
            # or a date-like prefix, do not silently discard malformed
            # characters merely because the value does not start with a digit.
            m=re.match(r'^('+'|'.join(sorted(names,key=len,reverse=True))+r')(.*)$',text)
            if not m:continue
            name,tail=m.groups()
            if not tail:continue
            if tail.startswith(':'):
                raw=tail[1:]
            elif re.match(r'[0-9A-Za-z?./+−–-]',tail):
                raw=tail
            elif re.match(r'^'+r'\s*'.join(map(re.escape,name))+r'\s+',original):
                # Explicitly separated nonnumeric text in the same OCR
                # token is unconfirmed; do not borrow a neighboring token.
                raw=tail
            else:continue
            is_date=name in ('결제일','납부일')
            parsed=re.fullmatch(full_date if is_date else year_month,raw)
            if not parsed:
                missing=True;continue
            try:
                groups=parsed.groups()
                if is_date:
                    y=int(groups[0]);mo=int(groups[1] or groups[3]);d=int(groups[2] or groups[4])
                    value=date(y,mo,d).strftime('%Y-%m')
                else:
                    value=date(int(groups[0]),int(groups[1] or groups[2]),1).strftime('%Y-%m')
            except (TypeError,ValueError):
                missing=True;continue
            score=t.get('score')
            observed.append((value,type(score) in (int,float) and .90<=score<=1))
        vals={v for v,_ in observed}
        label='원문 청구연월' if field=='printed_statement_month' else '원문 결제연월'
        if len(vals)>1:
            conflicts.append(label+' 표기 충돌 — 확정하지 않았습니다.')
        elif missing:
            conflicts.append(label+' 명시 표기 형식 또는 날짜 오류 — 확정하지 않았습니다.')
        elif len(vals)==1 and any(ok for _,ok in observed):
            result[field]=next(iter(vals))
        elif observed:
            conflicts.append(label+' 명시 판독 근거 미확정.')
    return result,warnings,conflicts

def explicit_installment_end(page,grid,period):
    """Only an exact printed 일시불/할부 usage heading can supply a default date."""
    if not period or period[0] is None:return None
    texts=[word(grid['meta'],'period')]
    texts.extend(t['text'] for t in page.get('tokens',[]) if t['box'][1]<.13*page['height'])
    for txt in texts:
        text=fold(txt)
        if not re.search(r'일시불[/·ㆍ및]?할부이용기간',text):continue
        # A heading without its own range is not independently sufficient.
        check=period_of({'tokens':[],'height':1},{'meta':{'period':{'text':txt}}})
        if check==period:return period[1].isoformat()
    return None

def as_date(raw,period,step,term,inst,scope_verified=True):
    text=fold(raw)
    # A complete printed year is not inferred from statement or system time.
    full=re.fullmatch(r'((?:19|20)[0-9]{2})[-./]([0-9]{1,2})[-./]([0-9]{1,2})',text)
    if full:
        try:d=date(*map(int,full.groups()))
        except ValueError:return None
        if period:
            a,b=period
            if b is not None and d>b:return None
            if not inst and a is not None and d<a:return None
        return d.isoformat()
    m=re.fullmatch(r'([0-9]{1,2})[-./]([0-9]{1,2})',text)
    if not m or not period or not scope_verified:return None
    a,b=period
    # The printed end alone never proves the start. A later installment
    # can refer to an older purchase; its round is not a printed date range.
    # Only a first installment may use the explicit current usage window.
    if a is None or b is None or a>b or (inst and (step!=1 or not term)):
        return None
    opts=[]
    for year in range(a.year,b.year+1):
        try:d=date(year,*map(int,m.groups()))
        except ValueError:continue
        if a<=d<=b:opts.append(d)
    return opts[0].isoformat() if len(opts)==1 else None

def similar(s,k):
    s=fold(s);return bool(s) and (k in s or SequenceMatcher(None,s,k).ratio()>=.61)

def anchor_number(cell):
    # The anchored route has not passed real OCR regression. Require two
    # high-confidence coherent readings in the original full cell. A lucky
    # offsetting error that preserves a subtotal is still unverified.
    if not isinstance(cell,dict) or cell.get('edge_ink'):return None
    alt=cell.get('alt')
    if not isinstance(alt,dict):return None
    def good(q):return type(q) in (int,float) and .80<=q<=1
    if not good(cell.get('score')) or not good(alt.get('score')):return None
    a,b=cell.get('text',''),alt.get('text','')
    x,y=cash(a),cash(b)
    def sign(v):
        v=fold(v).replace('−','-').replace('–','-')
        return v[:1] if v.startswith(('-', '+')) else ''
    return x if x is not None and x==y and sign(a)==sign(b) else None


def parse_cancel_row(r,page,index,witness_ok):
    # Receipt amount is not the current billing principal. Only the actual
    # signed printed amount can be retained; never infer the missing year or
    # a processing/completion date from the statement.
    issues={}
    def issue(k,msg):issues.setdefault(k,[]).append(msg)
    amountcell=r.get('process_amount') or {};value=anchor_number(amountcell)
    if value is None:issue('process_amount','취소금액 독립 고신뢰 원문 판독 미확정.')
    merchant=word(r,'merchant');mc=r.get('merchant') or {};ma=mc.get('alt') or {}
    if not merchant or mc.get('edge_ink') or mc.get('score',0)<.88 or (ma.get('text') and fold(ma['text'])!=fold(merchant)):
        issue('merchant','취소접수 가맹점 판독 미확정.')
    raw=word(r,'date');dt=None
    m=re.fullmatch(r'((?:19|20)\d{2})[-./](\d{1,2})[-./](\d{1,2})',fold(raw))
    if m:
        try:dt=date(*map(int,m.groups())).isoformat()
        except ValueError:pass
    dc=r.get('date') or {};da=dc.get('alt') or {}
    if dc.get('edge_ink') or dc.get('score',0)<.69 or (da.get('text') and fold(da['text'])!=fold(raw)):
        dt=None
    if dt is None:issue('date','취소접수 이용일 연도 또는 날짜 원문 미확정.')
    note='취소매출 접수내역(당월 청구 합계와 분리)'
    if raw:note+=' / 원문 이용일 '+raw
    product=word(r,'product');user=word(r,'card')
    if user:note+=' / 원문 이용자 '+user
    if product:note+=' / 원문 상품명 '+product
    return dict(page=page,source=f'{page}쪽 취소접수 {index+1}행',
                physical_row_id=r.get('physical_row_id') if witness_ok else None,
                date=dt,date_source='printed' if dt else None,merchant=merchant or None,
                process_amount=value,process_result='취소매출 접수',note=note,field_issues=issues)


def parse(doc):
    out=dict(issuer='SAMSUNG',layout='삼성카드 팩스형 이용내역 (일시불·할부·혜택)',rows=[],adjustments=[],checks=[],warnings=[],errors=[],covered_pages=[],excluded_pages=[],unread_pages=[],physical_pages=[],physical_required_pages=[])
    engine=None; done_months=set()
    for pg in doc.get('pages',[]):
        n=pg['page'];base=f'{n}쪽';err=out['errors'];page_err_start=len(err);rows=[];grid=pg.get('samsung_grid')
        if grid is None:
            try:
                from samsung_grid import extract
                from ocr_worker import make_engine
                if engine is None:engine=make_engine(2)
                grid=extract(pg,engine)
            except OCRFatalError:raise
            except Exception as e:
                err.append(f'{base}: 삼성 상세표의 칸과 인쇄 소계를 재판독할 수 없습니다.')
                out['unread_pages'].append({'page':n,'reason':'삼성 상세표 및 인쇄 소계의 원본 위치 미확정'});continue
        from samsung_row_witness import validate_witness
        witness_ok=validate_witness(grid)
        physical_ids=[v['physical_row_id'] for v in grid['physical_row_witness']] if witness_ok else None
        if not witness_ok:
            if grid.get('layout_mode')=='anchored_rows':
                err.append(f'{base}: 독립 날짜/원금 물리행 증거 미확정 — 미판독 행 가능성.')
            else:err.append(f'{base}: 원본 독립 도트행 및 전경 문자 밴드와 추출 상세행 1:1 확인 실패.')
        try:gs=grid['rows'];p=period_of(pg,grid)
        except (ValueError,KeyError,TypeError):
            err.append(f'{base}: 페이지 구조 오류.')
            out['unread_pages'].append({'page':n,'reason':'삼성 상세표 페이지 구조 오류'});continue
        if not p:err.append(f'{base}: 인쇄된 이용기간을 확정하지 못했습니다.')
        month=p[1].strftime('%Y-%m') if p else None
        labels,month_warnings,month_conflicts=printed_month_evidence(pg)
        out['warnings'].extend(f'{base}: {m}' for m in month_warnings)
        if p and p[0] is None:out['warnings'].append(f'{base}: 내부 이용기간 종료월은 확인했으나 시작일은 판독되지 않았습니다.')
        if month and month in done_months:
            err.append(f'{base}: 동일 이용기간 종료월에 전체합계 상세표가 중복됩니다. 묶음 경계를 확인하세요.')
        if month:done_months.add(month)
        period_end=explicit_installment_end(pg,grid,p)
        statement_scope=f'SAMSUNG:page:{n}'
        anchored=grid.get('layout_mode')=='anchored_rows'
        sections=grid.get('section_order') if anchored else ['normal','inst']
        if sections not in (['normal'],['inst'],['normal','inst']):
            err.append(f'{base}: 일시불/할부 원본 구역 증거 미확정.')
            out['unread_pages'].append({'page':n,'reason':'삼성 일시불/할부 원본 구역 증거 미확정'});continue
        group=sections[0]; section_index=0; section_rows=0
        subtotals={}; subtotal_issues={}; subtotal_blank_confirmed={}; subtotal_direct={}; last=None
        for ix,r in enumerate(gs):
            where=f'{base} 표 {ix+1}행'
            name=r['group']; merchant=word(r,'merchant');benefit=word(r,'benefit')
            issues={};confirmed=[]
            numeric_fields={'original':'original_amount','principal':'billed_principal','fee':'fee','balance':'remaining','benefit_amount':'benefit_amount','points':'points','sale':'installment_sale_amount'}
            def issue(k,msg):
                issues.setdefault(k,[])
                if msg not in issues[k]:issues[k].append(msg)
                err.append(f'{where}: {msg}')
            def opt_blank(k):
                c=r.get(k) or {}
                return c.get('optical_blank_verified') is True and c.get('ink') is False and not word(r,k) and not (c.get('alt') or {}).get('text')
            def textual(k,field,threshold=.69):
                c=r.get(k) or {};value=word(r,k);alt=(c.get('alt') or {}).get('text')
                if anchored and c.get('edge_ink'):issue(field,f'{k} 원문 열 경계 잉크 미확정.')
                if value and c.get('score',1)<threshold:issue(field,f'{k} 판독 신뢰도가 낮습니다.')
                normalize=card_identity if k=='card' else fold
                if alt and value and normalize(value)!=normalize(alt):issue(field,f'{k} 전체/칸 판독 불일치.')
            def readnum(k):
                if not r.get(k) or opt_blank(k):return None
                field=numeric_fields.get(k,k)
                cell=r[k];primary=cell.get('text','');alt=cell.get('alt') or {}
                if anchored:
                    val=anchor_number(cell)
                    if val is None:issue(field,f'{k} 독립 고신뢰 원문 숫자/부호 판독 미확정.')
                    return val
                reads=[(cash(primary),cell.get('score',1))]
                if alt.get('text'):reads.append((cash(alt['text']),alt.get('score',0)))
                valid=[(v,c) for v,c in reads if v is not None]
                if not valid:issue(field,f'{k} 숫자가 불명확합니다.');return None
                if any(v is None for v,_ in reads):issue(field,f'{k} 판독 경로 중 숫자가 불명확합니다.')
                if len(set(v for v,_ in valid))>1:
                    issue(field,f'{k} 전체/칸 숫자 판독 불일치.')
                if max(c for _,c in valid)<.69:issue(field,f'{k} 숫자 판독 신뢰도가 낮습니다.')
                return max(valid,key=lambda vc:vc[1])[0]
            if name.endswith('total'):
                target={'normal_total':'일시불합계','inst_total':'할부합계','total':'이용금액합계'}.get(name)
                if not target or not similar(merchant,target):err.append(f'{where}: 소계/총계 제목을 확인하지 못했습니다.')
                if name in subtotals:err.append(f'{where}: 중복된 소계/총계.')
                if anchored:
                    expected=group+'_total' if group in ('normal','inst') else 'total' if group=='total' else None
                    if name!=expected or (group in ('normal','inst') and section_rows==0):
                        err.append(f'{where}: 상세행/소계 원본 순서 불일치.')
                subtotals[name]={k:readnum(k) for k in ('principal','fee','balance','points')}
                subtotal_issues[name]=set(issues)
                subtotal_direct[name]={k for k in ('principal','fee') if anchor_number(r.get(k)) is not None}
                subtotal_blank_confirmed[name]={k for k in ('fee','balance','points') if opt_blank(k)}
                if subtotals[name]['principal'] is None:err.append(f'{where}: 인쇄 결제원금 합계가 비어 있습니다.')
                if anchored:
                    if name in ('normal_total','inst_total'):
                        section_index+=1
                        group=sections[section_index] if section_index<len(sections) else 'total'
                        section_rows=0
                    else:group='done'
                elif name=='normal_total':group='inst'
                elif name=='inst_total':group='total'
                else:group='done'
                last=None;continue
            if name!=group or name not in ('normal','inst'):err.append(f'{where}: 일시불/할부 범위가 맞지 않습니다.');continue
            section_rows+=1
            original,principal,fee,balance,ben,pts,sale=[readnum(k) for k in ('original','principal','fee','balance','benefit_amount','points','sale')]
            rawdate=word(r,'date'); card=word(r,'card'); installment=word(r,'installment'); step=term=None
            if name=='inst':
                m=re.fullmatch(r'(\d{1,2})[/／](\d{1,2})',fold(installment))
                if not m or not 1<=int(m[2])<=int(m[1]):
                    issue('installment_months','할부 개월/회차를 확정하지 못했습니다.');issue('installment_round','할부 개월/회차를 확정하지 못했습니다.')
                else:term,step=map(int,m.groups())
            date_iso=as_date(rawdate,p,step,term,name=='inst',scope_verified=bool(period_end));typ='할부' if name=='inst' else '일시불'
            undated_installment=None
            if date_iso is None and name=='inst' and step and step>1 and term and witness_ok and period_end and p and p[0]:
                from installment_date_evidence import evidence
                undated_installment=evidence(r.get('date',{}),r.get('installment',{}),p[0].isoformat(),p[1].isoformat(),n,r.get('physical_row_id'),f'{n}쪽 표 {ix+1}행')
            discount_carry=not rawdate and not card and not merchant and last is not None and name=='normal' and all(v is None for v in (original,principal,fee,balance,pts,sale)) and ben is not None and ben<0 and bool(benefit)
            # The row shape demonstrates a linked benefit, not that the date pixels are blank.
            date_blank_verified=bool(discount_carry and (r.get('date') or {}).get('blank_verified') is True and (r.get('date') or {}).get('blank_evidence')=='explicit_ancillary_section_visible_blank' and (r.get('date') or {}).get('ink') is False)
            if discount_carry:
                date_iso=None;merchant=last['merchant'];card=last['card'];typ='혜택차감'
                if not date_blank_verified:issue('date','부속 혜택 이용일 원본 공란 확인 필요.')
                # Original principal on the previous line already includes this discount: do not double bill.
                last['_extra']+=ben
            else:
                if not rawdate or (not date_iso and not undated_installment):issue('date','이용일을 인쇄 이용기간과 연결하지 못했습니다.')
                textual('date','date');textual('card','card');textual('merchant','merchant',.88)
                if not card or not re.search(r'\d',card):issue('card','이용카드 식별값 누락.')
                if not merchant or not re.search(r'[가-힣A-Za-z]',merchant):issue('merchant','가맹점 이름 누락.')
                if original is None:issue('original_amount','이용금액을 확인하지 못했습니다.')
                # Fully point-paid normal purchase can have blank principal. Validate signed credit independently.
                if principal is None:
                    if name=='normal' and original is not None and ben==-original and fold(benefit)=='포인트사용' and opt_blank('principal') and not any(k in issues for k in ('original_amount','benefit_amount','benefit_type')):principal=0
                    else:issue('billed_principal','원금 칸이 비었지만 전액 포인트 사용 근거가 없습니다.')
            textual('benefit','benefit_type')
            if name=='inst':
                textual('installment','installment_months');textual('installment','installment_round')
            if not discount_carry:
                for k,val in (('fee',fee),('balance',balance),('benefit_amount',ben),('points',pts),('benefit',benefit or None)):
                    if val is None:
                        field=numeric_fields.get(k,'benefit_type')
                        if opt_blank(k):confirmed.append(field)
                        elif field not in issues:issue(field,f'{k} 원문 공란 미확증.')
                if name=='normal' and not installment:
                    if opt_blank('installment'):confirmed.extend(['installment_months','installment_round'])
                    else:
                        issue('installment_months','할부 칸 원문 공란 미확증.')
                        issue('installment_round','할부 칸 원문 공란 미확증.')
                if name=='normal' and installment:
                    issue('type','일시불 영역에 할부 표시가 있습니다.')
                if any(k in issues for k in ('billed_principal','fee')):
                    issue('billed_amount','결제원금 또는 수수료 미확정.')
            billed=principal+(fee or 0) if principal is not None else None
            if anchored and ('billed_principal' in issues or 'fee' in issues or
                             (fee is None and not opt_blank('fee'))):billed=None
            row=dict(page=n,statement_month=month,statement_month_basis='usage_period_end' if month else None,usage_period_end_month=month,
                printed_statement_month=labels['printed_statement_month'],payment_month=labels['payment_month'],
                date=date_iso,merchant=merchant,original_amount=original,billed_principal=principal,
                fee=fee,billed_amount=billed,installment=installment or None,
                installment_months=term,installment_round=step,type=typ,card=card or None,remaining=balance,benefit_amount=ben,benefit_type=benefit or None,
                date_blank_eligible=discount_carry,date_blank_verified=date_blank_verified,
                ancillary_nonbilling_verified=False,
                physical_row_id=r.get('physical_row_id') if witness_ok else None,
                field_issues=issues,confirmed_blank_fields=sorted(set(confirmed)),
                linked_source=last['source'] if discount_carry and last else None,
                date_blank_evidence='explicit_ancillary_section_visible_blank' if date_blank_verified else None,
                date_source='printed' if date_iso and rawdate else None,date_role='usage' if date_iso and rawdate else None,installment_date_evidence=undated_installment,
                statement_scope=statement_scope,period_end=period_end,period_start=p[0].isoformat() if period_end and p and p[0] else None,
                period_end_source='printed_installment_window' if period_end else None,
                note='직전 거래의 부속 혜택(거래일 원본 공란 확인 필요)' if discount_carry and not date_blank_verified else ('직전 거래의 부속 혜택(원문 날짜 공란 확인)' if discount_carry else None),points=pts,point_type=word(r,'point_type') or None,installment_sale_amount=sale,source=f'{n}쪽 표 {ix+1}행',
                _group=name,_extra=0)
            if not discount_carry:last=row
            rows.append(row)
        if group!='done' or set(subtotals)!={k+'_total' for k in sections}|{'total'}:
            err.append(f'{base}: 일시불·할부·최종 합계가 모두 끝나지 않았습니다.')
        # Independent printed monetary checks for each block and page; never solve unknown values from totals.
        def check(desc,ex,av,metric=None,known=True):
            ok=known and av is not None and ex==av
            ci=dict(name=f'{base} {month or "?"} {desc}',expected=ex,actual=av,ok=ok,page=n,statement_month=month)
            if metric:ci['metric']=metric
            out['checks'].append(ci)
            if not ok:err.append(f'{base}: {desc} 차이.')
        # Before using an ancillary row as nonbilling zero, require the same
        # relation and parent equation that will be independently gated later.
        provisional=set()
        if len(err)==page_err_start:
            for i,v in enumerate(rows):
                if i==0 or v['type']!='혜택차감':continue
                parent=rows[i-1]
                exact_label=fold(v.get('benefit_type') or '') in {'청구할인','추가청구할인','청구할인추가'}
                same=bool(parent['type']=='일시불' and parent['source']==v.get('linked_source') and parent.get('page')==v.get('page')
                    and parent.get('statement_scope')==v.get('statement_scope') and parent.get('statement_month')==v.get('statement_month')
                    and parent.get('card') and parent.get('card')==v.get('card') and parent.get('merchant') and parent.get('merchant')==v.get('merchant'))
                numeric=all(v.get(k) is None for k in ('original_amount','billed_principal','fee','billed_amount','remaining','points')) and isinstance(v.get('benefit_amount'),int) and v['benefit_amount']<0
                equation=(parent.get('original_amount') is not None and parent.get('billed_principal') is not None and parent['original_amount']+(parent.get('benefit_amount') or 0)+parent['_extra']==parent['billed_principal'])
                if v.get('date_blank_verified') and not v.get('field_issues') and same and numeric and equation and exact_label:provisional.add(v['source'])
        def strict_value(v,key):
            if key in v.get('field_issues',{}):return None
            val=v.get(key)
            if isinstance(val,int) and not isinstance(val,bool):return val
            if key in v.get('confirmed_blank_fields',[]):return 0
            if v.get('source') in provisional and key in ('billed_principal','fee','remaining','points'):return 0
            return None
        for scope,expected in subtotals.items():
            rr=[v for v in rows if scope=='total' or v['_group']+'_total'==scope]
            for k,outk in [('principal','billed_principal'),('fee','fee'),('balance','remaining'),('points','points')]:
                terms=[strict_value(v,outk) for v in rr]
                actual=sum(terms) if all(x is not None for x in terms) else None
                metric=outk if scope=='total' and outk in ('billed_principal','fee') else None
                if expected[k] is not None:
                    check(scope+' '+k,expected[k],actual,metric,known=outk not in subtotal_issues.get(scope,set()))
                    if k in subtotal_direct.get(scope,set()) and out['checks'][-1]['ok']:out['checks'][-1]['printed_control_verified']=True
                    if actual is None or outk in subtotal_issues.get(scope,set()):out['checks'][-1]['candidate_scope_verified']=False
                elif k in subtotal_blank_confirmed.get(scope,set()) and actual==0:
                    # Optional source column visibly blank and every row known
                    # zero/blank: don't invent an independently printed 0.
                    continue
                else:
                    # Preserve a missing printed total as unknown, even when
                    # all currently observed rows sum to zero.
                    check(scope+' '+k,expected[k],actual,metric,known=False)
                    out['checks'][-1]['candidate_scope_verified']=False
                    err.append(f'{base}: {scope} {k} 인쇄 합계 또는 상세 범위 공란 미확인.')
        for v in rows:
            if v['type']=='일시불' and v['original_amount'] is not None and v['billed_principal'] is not None:
                if v['original_amount']+(v['benefit_amount'] or 0)+v['_extra']!=v['billed_principal']:
                    why='이용금액과 청구할인/포인트를 반영한 원금 불일치.'
                    err.append(f"{v['source']}: {why}")
                    for field in ('original_amount','billed_principal','benefit_amount','billed_amount'):
                        v['field_issues'].setdefault(field,[]).append(why)
            for k in ('_group','_extra'):del v[k]
        # Blank appearance is necessary but not sufficient: the same page must
        # have independently reconciled printed controls and no structural errors.
        page_checks=[c for c in out['checks'] if c.get('page')==n]
        page_structure_verified=len(err)==page_err_start and bool(page_checks) and all(c['ok'] for c in page_checks)
        by_source={v['source']:v for v in rows}
        for i,v in enumerate(rows):
            if v['type']!='혜택차감':continue
            linked=by_source.get(v.get('linked_source'))
            exact_label=fold(v.get('benefit_type') or '') in {'청구할인','추가청구할인','청구할인추가'}
            same=bool(linked and i>0 and rows[i-1] is linked and linked['type']=='일시불'
                and linked.get('statement_scope')==v.get('statement_scope') and linked.get('statement_month')==v.get('statement_month')
                and linked.get('card') is not None and linked.get('card')==v.get('card')
                and linked.get('merchant') and linked.get('merchant')==v.get('merchant')
                and linked.get('original_amount') is not None and linked.get('billed_principal') is not None)
            amount_ok=all(v.get(k) is None for k in ('original_amount','billed_principal','fee','billed_amount','remaining','points')) and isinstance(v.get('benefit_amount'),int) and v['benefit_amount']<0
            v['ancillary_nonbilling_verified']=bool(page_structure_verified and v['date_blank_verified'] and same and amount_ok and exact_label)
            if not v['ancillary_nonbilling_verified']:
                v['date_blank_verified']=False;v['date_blank_evidence']=None
                why='부속 혜택의 원문 연결 및 비청구 구조 검증 필요.'
                err.append(f"{v['source']}: {why}")
                for k in ('date','type','merchant','card','benefit_amount'):
                    v['field_issues'].setdefault(k,[]).append(why)

        if provisional and not all(v.get('ancillary_nonbilling_verified') for v in rows if v.get('source') in provisional):
            for c in out['checks']:
                if c.get('page')==n and ('normal_total' in c['name'] or ' total ' in c['name']):
                    c['actual']=None;c['ok']=False;c['candidate_scope_verified']=False
        for v in rows:
            if v['date_blank_verified'] and not page_structure_verified:
                v['date_blank_verified']=False
                v['date_blank_evidence']=None
                v['note']='직전 거래의 부속 혜택(동일 명세서 구조 검산 확인 필요)'
                err.append(f"{v['source']}: 부속 혜택 날짜 공란의 구조 검산 확인 필요.")
        adjustment_rows=[]
        if grid.get('cancel_detected'):
            if not grid.get('cancel_verified'):
                err.append(f'{base}: 취소접수 별도 행 경계 확인 필요.')
            for j,r in enumerate(grid.get('adjustment_rows',[])):
                adj=parse_cancel_row(r,n,j,witness_ok)
                adjustment_rows.append(adj)
                if adj['field_issues']:err.append(f'{base}: 취소접수 별도 행 판독 확인 필요.')
            # The cancellation receipt section has no independently printed
            # section total here. Never invent a total or include cancellations
            # in the printed current-billing amount. Core's review output
            # preserves actual adjustment fields separately.
            err.append(f'{base}: 취소접수 별도 인쇄합계 검증 필요.')
        if witness_ok:
            # Keep the physical inventory independently of final Row creation.
            # If a later parser stage loses/reorders a row the core still sees
            # the original independent witness and rejects normal storage.
            proof={'page':n,'row_ids':physical_ids}
            if anchored:proof['adjustment_row_ids']=grid.get('adjustment_witness',[])
            out['physical_pages'].append(proof)
            if anchored and [v.get('physical_row_id') for v in adjustment_rows]!=proof['adjustment_row_ids']:
                err.append(f'{base}: 취소접수 물리행 순서/개수 불일치.')
            if [v.get('physical_row_id') for v in rows]!=physical_ids:
                err.append(f'{base}: 원본 물리행 witness와 최종 거래행 순서/개수 불일치.')
        if anchored:
            # The legacy dot-rule path can continue its established normal
            # save contract. This new no-dot path is review-only until
            # independent real-document OCR validation is achieved.
            err.append(f'{base}: 신규 삼성 독립 날짜/원금 ROI 경로 — 실제 판독 검증 전 검토용.')
            q=grid.get('anchor_diagnostic') or {}
            if q.get('anchor_ambiguous') is not False or not witness_ok:
                err.append(f'{base}: 명암 후보 물리행 불일치/추가 행 가능성 — 추정 행은 추가하지 않았습니다.')
        for why in grid.get('layout_review_errors',[]):
            err.append(f'{base}: {why}')
        # Month ambiguity is a document-level block for normal storage,
        # without replacing the independent usage-period/physical/monetary
        # controls above by a misleading arithmetic failure.
        err.extend(f'{base}: {m}' for m in month_conflicts)
        out['rows'].extend(rows);out['adjustments'].extend(adjustment_rows);out['covered_pages'].append(n);out['physical_required_pages'].append(n)
    if not out['rows']:out['errors'].append('확정할 삼성 상세 행이 없습니다.')
    if not out['checks']:out['errors'].append('독립 인쇄 합계 대조가 없습니다.')
    out['errors']=list(dict.fromkeys(out['errors']))
    return out
