"""Shinhan monthly itemized purchases layout with installment and FX subsections."""
import re
from card_table import *

def short_date(s):
    s=tight(s)
    m=re.fullmatch(r'(20\d\d|\d\d)[./-](\d{1,2})[./-](\d{1,2})\.?',s)
    if m:return iso(('20'+m[1] if len(m[1])==2 else m[1]),m[2],m[3])
    return None

def _count(s):
    m=re.fullmatch(r'([0-9,]+)건',tight(s));return amount(m[1]) if m else None

def _inst(s):
    m=re.fullmatch(r'(\d{1,2})[/／](\d{1,2})',tight(s))
    if m and 1<=int(m[2])<=int(m[1])<=60:return f'{int(m[1])}/{int(m[2])}'
    return None

def labelled_purchase_state(ts):
    """Exactly one printed 일시불/할부 interval on one physical line."""
    from datetime import date
    candidates=set()
    label=r'일시불(?:[/·ㆍ]|및)?할부'
    d=r'(?:20\d{2})[.년/\-]+\d{1,2}[.월/\-]+\d{1,2}(?:일|\.)?'
    pattern=re.compile(label+r'(?:이용기간|기간)?[:：]?'+'('+d+r')[~～〜]('+d+')')
    top=[z for z in ts if z['y']<.07]
    for y in cluster([z['y'] for z in top],.005):
        zz=nearby(top,y,.005)
        chunks=[];line=''
        for z in sorted(zz,key=lambda v:v['x']):
            token=tight(z['t']);chunks.append((len(line),len(line)+len(token),z['s']));line+=token
        for m in pattern.finditer(line):
            score=[v for begin,end,v in chunks if begin<m.end() and end>m.start()]
            if not score or min(score)<.73:continue
            ds=dates(m.group(1))+dates(m.group(2))
            if len(ds)!=2:continue
            a,b=iso(*ds[0]),iso(*ds[1])
            if not a or not b or a>b or (date.fromisoformat(b)-date.fromisoformat(a)).days>62:continue
            candidates.add((a,b))
    return (next(iter(candidates)) if len(candidates)==1 else None, len(candidates)>1)

def labelled_purchase_window(ts):
    return labelled_purchase_state(ts)[0]

def _window(ts):
    line=tjoin(z for z in ts if z['y']<.07)
    years=dates(line) or dates(tight(line))
    if len(years)<2:return None
    a,b=iso(*years[0]),iso(*years[1])
    if not a or not b or a>b:return None
    from datetime import date
    if (date.fromisoformat(b)-date.fromisoformat(a)).days>62:return None
    return a,b

def _month(ts,total_y):
    line=tjoin(z for z in ts if z['y']<.07)
    years=dates(line)
    if not years:years=dates(tight(line))
    if len(years)<2:return None
    try:
        # Product window is labelled 일시불/할부, not 단기카드대출.
        first,second=years[:2]; a,b=iso(*first),iso(*second)
        if not a or not b or a>b:return None
        footer=tight(tjoin(z for z in ts if total_y<z['y']<total_y+.08))
        cutoff=re.search(r'당사[에예]?(\d{1,2})월\d{1,2}일',footer)
        if cutoff and int(cutoff[1])==int(second[1]):return b[:7]
        explicit=re.search(r'(20\d\d)년(\d{1,2})월(?:분|명세|청구)',tight(line))
        if explicit:return f'{int(explicit[1]):04d}-{int(explicit[2]):02d}'
    except ValueError:pass
    return None

def _header_month_evidence(ts):
    """Keep absent month metadata distinct from malformed or conflicting claims."""
    stated=set();payments=set();payment_months=set();stated_partial=set();payment_partial=set();bad_statement=False;bad_payment=False
    top=[z for z in ts if z['y']<.12]
    prefix=r'(?:청구연월|청구년월|청구월|명세연월|명세년월|명세월|이용대금명세서|명세서)'
    suffix=r'(?:이용대금명세서|명세서|청구분|청구연월|청구년월|청구월|명세연월|명세년월|명세월)'
    statement_field=r'(?:청구연월|청구년월|청구월|명세연월|명세년월|명세월)'
    payment_field=r'(?:결제연월|결제년월|결제월|납부연월|납부년월|납부월)'
    # Month OCR may contain a visibly wrong digit/letter. Do not parse a
    # shorter numeric prefix ("1" from "1O", "05" from "051") as a month.
    raw_month=r'(\d{4})(?:년|[./-])([0-9A-Za-z?]+)(?:월)?'
    prefix_month=re.compile(prefix+r'[:：]?'+raw_month)
    suffix_month=re.compile(raw_month+r'(?:분)?'+suffix)
    payment_prefix=re.compile(payment_field+r'[:：]?'+raw_month)
    payment_suffix=re.compile(raw_month+r'(?:분)?'+payment_field)
    full_date=r'(20\d{2})[.년/\-]+(\d{1,2})[.월/\-]+(\d{1,2})(?:일|\.)?(?!\d)'
    payment_date_field=r'(?:결제예정일|결제일|납부일|자동이체일)'
    payment_pattern=re.compile(payment_date_field+r'[:：]?'+full_date)
    payment_date_month_claim=re.compile(payment_date_field+r'[:：]?'+raw_month)
    # Explicit full-date values labelled as a month are malformed in either
    # label order, even when the date itself is a valid date.
    raw_day=r'\d{4}[년./-][0-9A-Za-z?]+[월./-][0-9A-Za-z?]+(?:일|\.)?(?:분)?'
    statement_day_prefix=re.compile(prefix+r'[:：]?'+full_date)
    statement_day_suffix=re.compile(raw_day+suffix)
    payment_day_prefix=re.compile(payment_field+r'[:：]?'+full_date)
    payment_day_suffix=re.compile(raw_day+payment_field)
    other_role=re.compile(r'(?:결제예정일|결제일|납부일|자동이체일|이용기간|결제연월|결제년월|결제월|납부연월|납부년월|납부월)[:：]?$|[~～〜]$')
    statement_role=re.compile(statement_field+r'[:：]?$')
    date_tail=re.compile(r'^(?:[./-][0-9A-Za-z?]+|[0-9A-Za-z?]+일)')
    for y in cluster([z['y'] for z in top],.005):
        zz=nearby(top,y,.005);line='';chunks=[]
        for z in sorted(zz,key=lambda q:q['x']):
            token=tight(z['t']);chunks.append((len(line),len(line)+len(token),z['s']));line+=token
        def reliable(m):
            scores=[q for a,b,q in chunks if a<m.end() and b>m.start()]
            return bool(scores and all(.73<=q<=1 for q in scores))
        def eligible_suffix(m):
            # Do not borrow the value of a preceding labelled date/role.
            before=line[:m.start()]
            return not other_role.search(before) and not statement_role.search(before)
        def explicit_claims(field,pref,suff,partial):
            # A generic title (명세서) is allowed without a date. An explicit
            # month field with a delimiter or value-like text is not absence.
            # Check claims that the year+month regex could not even parse,
            # e.g. 명세월:XX or 청구월:. Keep the same confidence requirement.
            prefix_hits={m.start() for m in pref.finditer(line)}
            suffix_hits={m.end() for m in suff.finditer(line) if eligible_suffix(m)}
            claim=re.compile(field+r'([:：])?([0-9A-Za-z?./년월일-]+)?')
            for m in claim.finditer(line):
                colon,value=m.groups()
                label_end=m.end()-len(colon or '')-len(value or '')
                if m.start() in prefix_hits:continue
                if not colon and label_end in suffix_hits:continue
                if (colon or value) and reliable(m):
                    # A legible month without a year is partial, not false.
                    # Never invent a year; retain the month number only to
                    # detect conflicting explicitly printed claims.
                    v=re.fullmatch(r'(\d{1,2})(?:월)?',value or '')
                    if v and 1<=int(v[1])<=12:partial.add(int(v[1]))
                    else:return True
            return False
        if (any(reliable(m) for m in statement_day_prefix.finditer(line))
            or any(reliable(m) and eligible_suffix(m) for m in statement_day_suffix.finditer(line))
            or explicit_claims(statement_field,prefix_month,suffix_month,stated_partial)):
            bad_statement=True
        if (any(reliable(m) for m in payment_day_prefix.finditer(line))
            or any(reliable(m) and eligible_suffix(m) for m in payment_day_suffix.finditer(line))
            or explicit_claims(payment_field,payment_prefix,payment_suffix,payment_partial)):
            bad_payment=True
        # Payment months remain distinct from the statement month. They must
        # agree with each other and with a full printed payment date, if any.
        for pattern,values,is_payment,is_prefix in (
            (prefix_month,stated,False,True),(suffix_month,stated,False,False),
            (payment_prefix,payment_months,True,True),(payment_suffix,payment_months,True,False),
        ):
            for m in pattern.finditer(line):
                if not reliable(m) or (not is_prefix and not eligible_suffix(m)):continue
                yy,mo=m.groups()
                if (not re.fullmatch(r'\d{1,2}',mo) or not 1900<=int(yy)<=2100
                    or not 1<=int(mo)<=12
                    or (is_prefix and date_tail.match(line[m.end():]))):
                    if is_payment:bad_payment=True
                    else:bad_statement=True
                    continue
                values.add(f'{int(yy):04d}-{int(mo):02d}')
        # A printed payment date may omit its day/year. Do not guess either,
        # but never treat an explicit invalid year-month as absent evidence.
        for m in payment_date_month_claim.finditer(line):
            if reliable(m):
                yy,mo=m.groups()
                if not re.fullmatch(r'\d{1,2}',mo) or not 1900<=int(yy)<=2100 or not 1<=int(mo)<=12:
                    bad_payment=True
                else:payment_partial.add(int(mo))
        for m in payment_pattern.finditer(line):
            if reliable(m):
                d=iso(*m.groups())
                if d:payments.add(d);payment_months.add(d[:7])
                else:bad_payment=True
    bad_statement=bad_statement or len(stated_partial|{int(v[5:]) for v in stated})>1
    bad_payment=bad_payment or len(payment_partial|{int(v[5:]) for v in payment_months})>1
    return (next(iter(stated)) if len(stated)==1 and not bad_statement else None,
            next(iter(payment_months)) if len(payment_months)==1 and len(payments)<=1 and not bad_payment else None,
            bad_statement or bad_payment or len(stated)>1 or len(payments)>1 or len(payment_months)>1)

def statement_month_evidence(ts,total_y,scope_month,period,period_conflict=False):
    """Preserve existing internal statement scope, never substitute another date role.

    A receipt cutoff corroborates a usage window, not a printed payment date.
    """
    printed,payment,conflict=_header_month_evidence(ts)
    usage=period[1][:7] if period else None
    footer=tight(tjoin(z for z in ts if total_y<z['y']<total_y+.08))
    cutoff=re.search(r'당사[에예]?(\d{1,2})월\d{1,2}일',footer)
    cutoff_verified=bool(cutoff and period and '접수' in footer and '전표' in footer
                         and int(cutoff[1])==int(period[1][5:7]))
    if printed and scope_month and printed!=scope_month and not (cutoff_verified and usage==scope_month):conflict=True
    if period_conflict:conflict=True
    basis=None
    if scope_month and not conflict:
        if printed==scope_month:basis='printed_statement'
        elif usage==scope_month and cutoff_verified:basis='usage_period_end'
    return dict(statement_month_basis=basis,printed_statement_month=printed,
                payment_month=payment,usage_period_end_month=usage),conflict

def raw_blank(tab, y, col, dy=.0065):
    if source_val(tab.ts,y,*col,dy)[0]:return False
    if tab.img is None:return True # synthetic tokens only
    a,b=col
    patch=tab.img[max(0,int((y-dy)*tab.h)):min(tab.h,int((y+dy)*tab.h)),max(0,int(a*tab.w)):min(tab.w,int(b*tab.w))]
    # Do not interpret a thresholded faint glyph as blank.
    return patch.size>0 and int(patch.min())>=240 and int(patch.max())-int(patch.min())<=15

def native_date_blank_verified(doc,p,tab,y,col,dy=.0065):
    """Use exact native PDF raster only; no deskew transform or uncertain source."""
    if not raw_blank(tab,y,col) or tab.img is None or getattr(tab,'deskew_angle',None)!=0:return False
    source=doc.get('_source_pdf_bytes') or doc.get('_source_pdf')
    if not source:return False
    try:
        from pathlib import Path
        import pypdfium2 as pdf
        from math import ceil
        from scan_geometry import verify_native_blank_roi
        with pdf.PdfDocument(source if isinstance(source,bytes) else Path(source)) as source_doc:
            if len(source_doc)!=len(doc.get('pages',[])) or not 1<=p['page']<=len(source_doc):return False
            page=source_doc[p['page']-1]
            try:
                dpi=doc.get('dpi')
                if not isinstance(dpi,(int,float)) or dpi<=0:return False
                w,h=page.get_size()
                # This app's OCR emits a full-page PDFium render at doc.dpi.
                # Any mismatch (rotation/crop/deskew/size) is not suitable.
                if page.get_rotation()!=0 or (p.get('width'),p.get('height'))!=(tab.w,tab.h):return False
                if (ceil(w*dpi/72),ceil(h*dpi/72))!=(tab.w,tab.h):return False
                a,b=col
                g={'rotation':0,'deskew_degrees':0,'crop':(0,0,0,0),'page_bbox':page.get_bbox()}
                return verify_native_blank_roi(page,(a,max(0,y-dy),b,min(1,y+dy)),g)
            finally:page.close()
    except Exception:return False

def transaction_centers(tab,cols,y0,y1):
    dates=tab.centers(*cols['date'],y0,y1,.0058)
    ps=tab.centers(*cols['principal'],y0,y1,.0058)
    ms=tab.centers(*cols['merchant'],y0,y1,.0058)
    extra=[];subtotals={}
    for y in ps:
        if any(abs(y-d)<=.007 for d in dates) or not any(abs(y-m)<=.0045 for m in ms):continue
        label=tight(source_val(tab.ts,y,*cols['merchant'],.0065)[0])
        if label in ('일시불합계','할부합계','연회비합계') and all(not source_val(tab.ts,y,*cols[k],.0065)[0] for k in ('date','card','orig')):
            subtotals[y]=label
        else:extra.append((y,label))
    # Unconstrained union over money/name columns also matches printed
    # subtotals and auxiliary detail. Only the explicit annual-fee section is
    # supported; other unexplained rows remain caught by printed count checks.
    groups={}
    for y,label in sorted(subtotals.items()):
        if label!='연회비합계':continue
        before=[z for z in subtotals if z<y and subtotals[z] in ('일시불합계','할부합계')]
        if not before:continue
        lo=max(before)
        candidates=[(z,n) for z,n in extra if lo<z<y]
        if not candidates or not all(raw_blank(tab,z,cols['date']) for z,_ in candidates):continue
        if not all(n=='기본연회비' or n.startswith('서비스연회비') for _,n in candidates):continue
        groups[lo]=subtotals[lo];groups[y]=label
        dates.extend(z for z,_ in candidates)
    return sorted(dates),groups

def explicit_annual_fee(y,merchant,subtotals,tab,cols):
    preceding=[v for v in subtotals if v<y]
    following=[v for v in subtotals if v>y]
    return (bool(preceding and following) and subtotals[min(following)]=='연회비합계'
        and (tight(merchant)=='기본연회비' or tight(merchant).startswith('서비스연회비'))
        and raw_blank(tab,y,cols['date'])
        and all(not source_val(tab.ts,y,*cols[k],.0065)[0] for k in ('card','orig','inst')))

def independent_page_witness(tab,cols,y0,y1,ys):
    from shinhan_row_witness import physical_bands,match_positions,inventory_ids
    # Page geometry only; do not use row totals/amounts as positional proof.
    if tab.img is None:return None
    events={k:tab.centers(*cols[k],y0,y1,.0058) for k in ('date','principal','merchant')}
    phys,amb=physical_bands(events)
    def is_printed_subtotal(y):
        label=tight(source_val(tab.ts,y,*cols['merchant'],.0065)[0])
        return (label in ('일시불합계','할부합계','연회비합계')
                and not source_val(tab.ts,y,*cols['date'],.0065)[0]
                and not source_val(tab.ts,y,*cols['card'],.0065)[0]
                and not source_val(tab.ts,y,*cols['orig'],.0065)[0])
    phys=[y for y in phys if not is_printed_subtotal(y)]
    amb=[y for y in amb if not is_printed_subtotal(y)]
    report=match_positions(phys,ys)
    report['orphan_or_overlap']=len(amb)
    report['ok']=report['ok'] and not amb
    ids,linked=inventory_ids(tab.page_number,tab.h,phys,ys)
    if len(ids)!=len(set(ids)):
        report['ok']=False;report['duplicate_inventory_ids']=True
    report['inventory_verified']=bool(ids and not amb and len(ids)==len(set(ids)))
    return report,ids,linked

def parse(doc):
    r=start('SHINHAN','신한 이번달 내실 금액·총합계형')
    for p in doc.get('pages',[]):
        pn=p['page'];label=f'{pn}쪽';tab=Table(p);ts=tab.ts
        page_check_start=len(r['checks'])
        heads=[z for z in ts if z['y']<.28 and ('이용일자' in tight(z['t']) ) and z['x']<.22]
        total=[z for z in ts if tight(z['t']).replace(' ','') in ('총합계','총합게','총합겨','총합') and .10<z['x']<.35]
        if len(heads)!=1 or len(total)!=1:
            error(r,label+' 거래 표머리/총합계 위치 미확인');continue
        head=heads[0];tot=total[0];y0=head['y']+.012;y1=tot['y']-.008
        if y1<=y0:error(r,label+' 거래영역 역전');continue
        dx=head['x0']-.060
        if abs(dx)>.045:error(r,label+' 지원하지 않는 열 배치');continue
        window=_window(ts)
        direct_period,period_conflict=labelled_purchase_state(ts)
        if direct_period and window and direct_period!=window:period_conflict=True;direct_period=None
        if period_conflict:error(r,label+' 일시불/할부 인쇄기간 상충')
        if not window:error(r,label+' 이용기간 범위 미확인')
        month=_month(ts,tot['y'])
        month_evidence,month_conflict=statement_month_evidence(ts,tot['y'],month,direct_period,period_conflict)
        # Compatibility path: a previously unresolved scope can be established
        # only by a unique explicit printed statement label corroborated by the
        # same page's independently labelled purchase window. Payment dates
        # alone never create the internal statement-month scope.
        if (month is None and not month_conflict and direct_period and window==direct_period
            and month_evidence['printed_statement_month']==direct_period[1][:7]):
            month=month_evidence['printed_statement_month']
            month_evidence,month_conflict=statement_month_evidence(ts,tot['y'],month,direct_period,period_conflict)
        if month_conflict:error(r,label+' 명세월 인쇄 근거 상충')
        if month is not None and not month_evidence['statement_month_basis']:error(r,label+' 명세월 출처 미확인')
        cols0={'date':(.047,.112),'card':(.113,.166),'merchant':(.166,.344),'orig':(.346,.408),
               'inst':(.412,.465),'principal':(.469,.54),'fee':(.543,.622),'benefit':(.625,.686),'adj':(.688,.754),'remaining':(.758,.835)}
        cols={k:(a+dx,b+dx) for k,(a,b) in cols0.items()}
        ys,subtotals=transaction_centers(tab,cols,y0,y1)
        tab.page_number=pn
        r.setdefault('physical_required_pages',[]).append(pn)
        proof=independent_page_witness(tab,cols,y0,y1,ys)
        linked=[None]*len(ys)
        if proof is not None:
            witness,ids,candidate_links=proof
            r.setdefault('physical_witness',[]).append({'page':pn,**witness})
            if witness['inventory_verified']:
                r.setdefault('physical_pages',[]).append({'page':pn,'row_ids':ids})
                linked=candidate_links
            if not witness['ok']:error(r,label+' 독립 물리행 위치와 추출행 1:1 불일치')
        else:error(r,label+' 독립 원본 물리행 증거를 확인하지 못했습니다.')
        cells=tab.cells(ys+[tot['y']],cols,.0065)
        page_rows=[]
        for ix,(y,c) in enumerate(zip(ys,cells),1):
            loc=f'{label} {ix}행';row_error_start=len(r['errors']);merchant_errors=len(r['errors']);merchant=name_field(r,c['merchant'],loc+' 가맹점')
            merchant_confident=len(r['errors'])==merchant_errors
            annual_fee=explicit_annual_fee(y,merchant,subtotals,tab,cols)
            date_errors=len(r['errors'])
            dt=field(r,c['date'],loc+' 이용일',short_date,not annual_fee)
            printed_date=bool(dt and len(r['errors'])==date_errors)
            visible_blank=bool(annual_fee and merchant_confident and not dt and len(r['errors'])==date_errors
                               and tab.img is not None and getattr(tab,'deskew_angle',None)==0
                               and not c['date'][0] and not c['date'][2] and raw_blank(tab,y,cols['date']))
            native_blank=bool(visible_blank and native_date_blank_verified(doc,p,tab,y,cols['date']))
            financial_errors=len(r['errors'])
            principal=field(r,c['principal'],loc+' 원금',required=True)
            fee=field(r,c['fee'],loc+' 수수료');adj=field(r,c['adj'],loc+' 혜택 금액')
            remaining=field(r,c['remaining'],loc+' 잔액')
            orig_text=best(c['orig'],tight) or ''
            fx=bool(re.fullmatch(r'[+-]?\d+(?:,\d{3})*\.\d{1,2}',orig_text))
            if fx:
                def fx_amount(s):
                    s=tight(s).replace('−','-')
                    return s if re.fullmatch(r'[+-]?\d+(?:,\d{3})*\.\d{1,2}',s) else None
                orig_text=field(r,c['orig'],loc+' 외화 이용금액',fx_amount,True)
                orig=None
            else:orig=field(r,c['orig'],loc+' 이용금액')
            inst=field(r,c['inst'],loc+' 할부 기간/회차',_inst)
            kind=field(r,c['benefit'],loc+' 혜택 구분',tight) or None
            cancel=bool((orig is not None and orig<0) or (principal is not None and principal<0) or kind=='취소')
            # Installment purchase dates and adjustment dates may predate the
            # current bill's purchase window; do not reject historical originals.
            outside_window=bool(dt and window and (dt>window[1] or (dt<window[0] and not inst and not cancel)))
            if outside_window:
                error(r,loc+' 이용기간 밖 날짜');printed_date=False
            card=field(r,c['card'],loc+' 카드별칭',tight)
            # The annual-fee row's independently read numeric and ancillary
            # fields cannot be unresolved, even when the date ROI is blank.
            fee_row_verified=bool(visible_blank and principal is not None and len(r['errors'])==financial_errors
                                  and all(not c[k][0] and not c[k][2] for k in ('card','orig','inst')))
            if card and not re.fullmatch(r'(?:본인|가족|법인)[0-9*]{1,5}',card):
                error(r,loc+' 카드별칭 형식 미확인');card=None
            row=dict(page=pn,physical_row_id=linked[ix-1],statement_month=month,**month_evidence,date=dt,merchant=merchant or '',original_amount=orig,
                     statement_scope=f'p{pn}',date_source='printed' if printed_date else None,date_role='usage' if printed_date else None,
                     date_blank_eligible=bool(annual_fee and merchant_confident and not dt),date_blank_verified=fee_row_verified,
                     date_blank_evidence=('native_raw_render_blank' if native_blank else 'explicit_ancillary_section_visible_blank') if fee_row_verified else None,
                     period_end=direct_period[1] if direct_period else None,period_end_source='printed_installment_window' if direct_period else None,statement_card_verified=False,
                     billed_principal=principal,fee=fee,billed_amount=None if principal is None else principal+(fee or 0),
                     installment=inst,type='연회비' if annual_fee else ('취소' if cancel else ('해외' if fx else ('할부' if inst else '일시불'))),
                     card=card,cancel=cancel,benefit_type=kind,benefit_amount=adj,remaining=remaining,
                     installment_months=int(inst.split('/')[0]) if inst else None,installment_round=int(inst.split('/')[1]) if inst else None,
                     foreign_amount=orig_text if fx else None,source=f'p{pn}:{ix}')
            issues=collect_row_issues(r,row_error_start,loc,{'가맹점':'merchant','이용일':'date','원금':'billed_principal','수수료':'fee','혜택 금액':'benefit_amount','잔액':'remaining','외화 이용금액':'foreign_amount','이용금액':'original_amount','할부 기간/회차':'installment','혜택 구분':'benefit_type','카드별칭':'card'})
            if principal is None:issue_add(issues,'billed_principal','필수 원금 미판독')
            if not merchant:issue_add(issues,'merchant','필수 가맹점 미판독')
            if not dt and not annual_fee:issue_add(issues,'date','필수 이용일 미판독')
            # A printed candidate outside the verified purchase window is
            # not a confirmed usage date. Keep its issue so review export
            # blanks the main cell; never substitute an ancillary date.
            if outside_window:
                issue_add(issues,'date','인쇄 이용기간 밖 날짜: 이용일 원문 재확인')
            elif dt and window and dt<window[0]:
                # Historical installment/cancellation can predate the window,
                # but only with independently readable supporting columns.
                historical_ok=bool((inst and 'installment' not in issues) or
                    (cancel and 'original_amount' not in issues and 'billed_principal' not in issues
                     and ((orig is not None and orig<0) or (principal is not None and principal<0))))
                if not historical_ok:
                    issue_add(issues,'date','이전 이용일의 할부·취소 근거 미확정')
                    row['date_source']=None;row['date_role']=None
            if period_conflict or month_conflict or (month is not None and not month_evidence['statement_month_basis']) or (month is None and month_evidence['printed_statement_month'] is not None):issue_add(issues,'statement_month','명세월 또는 인쇄 이용기간/출처 상충')
            optional={'fee':'fee','benefit_amount':'adj','remaining':'remaining','benefit_type':'benefit','card':'card','installment':'inst'}
            if not fx:optional['original_amount']='orig'
            # In a proven annual-fee section, card alias, original purchase
            # and installment fields are structurally not applicable. Both
            # readings must be absent; don't copy another transaction/card.
            structural_blanks=[]
            if fee_row_verified:
                for key,col in (('card','card'),('original_amount','orig'),('installment','inst')):
                    if row.get(key) is None and not c[col][0] and not c[col][2]:
                        optional.pop(key,None);structural_blanks.append(key)
            blanks=optional_evidence(r,row,issues,tab,y,cols,c,loc,optional,.0065)+structural_blanks
            if 'installment' in issues:
                issue_add(issues,'installment_months','할부 기간/회차 미확인')
                issue_add(issues,'installment_round','할부 기간/회차 미확인')
            elif 'installment' in blanks:blanks.extend(['installment_months','installment_round'])
            if 'billed_principal' in issues or 'fee' in issues:
                issue_add(issues,'billed_amount','원금 또는 수수료 미확인')
            if any(k in issues for k in ('original_amount','billed_principal','benefit_type')):
                issue_add(issues,'type','거래 구분 근거 미확인')
                issue_add(issues,'cancel','취소 여부 근거 미확인')
            row['field_issues']=issues;row['confirmed_blank_fields']=blanks
            if annual_fee and any(k in issues for k in ('billed_principal','fee','merchant','original_amount','card','installment')):
                row['date_blank_verified']=False;row['date_blank_evidence']=None
            page_rows.append(row)
        previous=y0;section_evidence=True
        for sy,sc in zip(sorted(subtotals),tab.cells(sorted(subtotals),cols,.0065)):
            before_errors=len(r['errors'])
            printed=name_field(r,sc['merchant'],label+' 표준 소계 이름')
            if tight(printed)!=subtotals[sy]:error(r,label+' 표준 소계 재확인 실패')
            expected=field(r,sc['principal'],label+' 구간 소계 원금',required=True)
            actual=verified_sum([row for y,row in zip(ys,page_rows) if previous<y<sy],'billed_principal',strict=tab.img is not None)
            check(r,label+' '+subtotals[sy]+' 원금',expected,actual)
            if len(r['errors'])!=before_errors or expected is None or expected!=actual:section_evidence=False
            previous=sy
        tc=cells[-1]
        n=field(r,tc['orig'],label+' 건수',_count,True)
        sums={}
        for key,col in [('billed_principal','principal'),('fee','fee'),('benefit_amount','adj'),('remaining','remaining')]:
            ex=field(r,tc[col],label+' 총합계',required=key=='billed_principal')
            ac=verified_sum(page_rows,key,strict=tab.img is not None)
            if ex is not None or ac is None or ac or key=='billed_principal':check(r,label+' '+{'billed_principal':'원금','fee':'수수료','benefit_amount':'혜택','remaining':'잔액'}[key],ex,ac,key,pn)
            sums[key]=ex
        check(r,label+' 이용건수',n,len(page_rows),'rows',pn)
        # Verify the independent cardholder summary (the printed payment includes fee).
        upper=[z for z in ts if z['y']<head['y']-.007]
        hpay=[amount(tight(z['t'])[:-1]) for z in upper if z['x']>.75 and tight(z['t']).endswith('원')]
        hcount=[_count(z['t']) for z in upper if .60<z['x']<.88 and _count(z['t']) is not None]
        if len(hpay)==len(hcount)==1:
            check(r,label+' 상단 결제금액',hpay[0],verified_sum(page_rows,'billed_amount',strict=tab.img is not None),'billed_amount',pn)
            check(r,label+' 상단 이용건수',hcount[0],len(page_rows),'rows',pn)
        else:error(r,label+' 상단 결제금액/이용건수 미확인')
        scope_checks=r['checks'][page_check_start:]
        # Unresolved optional details on other rows still block confirmed
        # monetary totals, but do not revoke this proven fee row's own
        # original date absence. Its date evidence depends on exact period,
        # section and whole-statement principal/count independently verified.
        date_scope_checks=[c for c in scope_checks if c.get('metric') in (None,'rows','billed_principal')]
        # Optional billing month is not the physical statement identity. A
        # direct, unconflicted purchase period and the independent controls
        # can prove the annual-fee blank date without an inferred month.
        month_scope_ok=(month is None and month_evidence['printed_statement_month'] is None
                        or month is not None and bool(month_evidence['statement_month_basis']))
        scope_ok=(month_scope_ok and not month_conflict and bool(direct_period) and not period_conflict and section_evidence and n is not None and n==len(page_rows)
                  and len(hpay)==len(hcount)==1 and hcount[0]==len(page_rows)
                  and all(c['ok'] for c in date_scope_checks))
        for ix,row in enumerate(page_rows,1):
            if row.get('type')!='연회비' or row.get('date') is not None:continue
            if not scope_ok:
                row['date_blank_eligible']=False
                row['date_blank_verified']=False
                row['date_blank_evidence']=None
            if not row.get('date_blank_verified'):
                error(r,f'{label} {ix}행 연회비 원문 날짜 공란 복수 근거 미확증')
                issue_add(row['field_issues'],'date','연회비 원문 날짜 공란 복수 근거 미확증')
        r['rows']+=page_rows;r['covered_pages'].append(pn)
    duplicate_pages(r)
    if not r['rows']:error(r,'판독된 거래행 없음')
    return r
