"""KB 이용내역/별도 미포함 명세 variant. A printed missing continuation blocks export."""
import re
from card_table import *

def _rangedate(s,window):
    m=re.fullmatch(r'(\d\d)[./-]?(\d\d)',tight(s))
    if not m or not window:return None
    candidates=[iso(y,m[1],m[2]) for y in set([int(window[0][:4]),int(window[1][:4])])]
    hits=[d for d in candidates if d and window[0]<=d<=window[1]]
    return hits[0] if len(hits)==1 else None

def _printed_range(ts):
    groups=sorted((z for z in ts if z['y']<.15),key=lambda z:(round(z['y']/.007),z['x']))
    for z in groups:
        if '~' not in z['t'] and '할부' not in z['t']:continue
        line=tjoin(nearby(groups,z['y'],.006))
        pairs=dates(line)
        if len(pairs)>=2:
            lo,hi=iso(*pairs[0]),iso(*pairs[1])
            if lo and hi and lo<=hi:
                from datetime import date
                if (date.fromisoformat(hi)-date.fromisoformat(lo)).days<=62:return (lo,hi)
    return None

def parse(doc):
    r=start('KB','KB 카드 이용내역·이용금액/이번달 결제금액형')
    r['physical_pages']=[];r['physical_required_pages']=[]
    from kb_physical import inventory,trailing_ink,total_boundary
    import hashlib
    seen_pixels=set()
    for p in doc.get('pages',[]):
        pn=p['page'];label=f'{pn}쪽';tab=Table(p);ts=tab.ts
        if tab.img is not None:
            if tab.img.shape!=(p['height'],p['width']):error(r,label+' 원문 이미지와 OCR 좌표 크기 불일치')
            digest=hashlib.sha256(tab.img.tobytes()).digest()
            if digest in seen_pixels:error(r,label+' 원문 이미지 중복')
            seen_pixels.add(digest)
        datehead=[z for z in ts if .04<z['y']<.32 and .08<z['x']<.22 and tight(z['t']) in ('이용일','이용일자')]
        totals=[z for z in ts if .04<z['x']<.38 and re.search(r'합계\d+건',tight(z['t']))]
        # Some OCR engines split 합계, number, 건.
        for z in ts:
            if .04<z['x']<.25 and tight(z['t'])=='합계' and not any(abs(z['y']-v['y'])<.006 for v in totals):
                s=tight(tjoin(a for a in nearby(ts,z['y'],.005) if a['x']<.33))
                if re.search(r'합계\d+건',s):totals.append(z)
        if totals:datehead=[z for z in datehead if z['y']<min(t['y'] for t in totals)]
        if len(datehead)!=1 or not totals:error(r,label+' 이용내역 표머리/합계 건수 미확인');continue
        head=datehead[0]; pair=sorted((z for z in totals if z['y']>head['y']+.03),key=lambda z:z['y'])
        if not pair:error(r,label+' 이용내역 끝 미확인');continue
        tot=pair[0];dx=head['x']-.149
        if abs(dx)>.032:error(r,label+' 지원하지 않는 열 배치');continue
        rg=_printed_range(ts)
        if not rg:error(r,label+' 이용기간 범위 미확인')
        # Period is the actual 이용기간. The bill month is only populated when the
        # separately printed 매출전표 접수 기준 date corroborates the ending month.
        cutoff=[d for z in ts if .05<z['y']<head['y'] and ('접수' in z['t'] or '전표' in z['t']) for d in dates(tjoin(nearby(ts,z['y'],.005)))]
        month=rg[1][:7] if rg and any(iso(*d) and iso(*d)[:7]==rg[1][:7] for d in cutoff) else None
        if not month:error(r,label+' 청구연월 근거 미확인')
        cols={k:(a+dx,b+dx) for k,(a,b) in {'card':(.055,.123),'date':(.125,.171),'merchant':(.174,.339),'location':(.345,.531),'orig':(.534,.655),'fx':(.66,.769),'pay':(.774,.891),'point':(.896,.953)}.items()}
        ys=tab.centers(*cols['date'],head['y']+.016,tot['y']-.009,.0048)
        # A cardholder 소계 lies just above the grand total: it has no date band.
        xs=tab.cells(ys+[tot['y']],cols,.0054);rows=[]
        for ix,(y,c) in enumerate(zip(ys,xs),1):
            loc=f'{label} {ix}행';row_error_start=len(r['errors'])
            dt=field(r,c['date'],loc+' 이용일',lambda s:_rangedate(s,rg),True)
            merchant=name_field(r,c['merchant'],loc+' 가맹점')
            orig=field(r,c['orig'],loc+' 이용금액',won_amount,required=True);pay=field(r,c['pay'],loc+' 이번달 결제금액',won_amount,required=True)
            card=field(r,c['card'],loc+' 카드별칭',tight)
            if card and not re.fullmatch(r'[가-힣A-Za-z]+[0-9*]{1,4}',card):
                error(r,loc+' 카드별칭 형식 미확인');card=None
            cancel=bool((orig is not None and orig<0) or (pay is not None and pay<0))
            if orig is not None and pay is not None and orig*pay<0:error(r,loc+' 이번달 결제금액/이용금액 부호 상충')
            loc_text=field(r,c['location'],loc+' 가맹점 소재지',clean)
            def fx_norm(v):
                v=tight(v)
                return v if re.fullmatch(r'[+-]?\d+(?:,\d{3})*(?:[.]\d{1,2})?',v) else None
            fx=field(r,c['fx'],loc+' 현지금액',fx_norm)
            point=field(r,c['point'],loc+' 적립예정 포인트')
            row=dict(location=loc_text,foreign_amount=fx,points=point,page=pn,statement_month=month,date=dt,merchant=merchant or '',original_amount=orig,
                         billed_principal=None,fee=None,billed_amount=pay,installment=None,type='취소' if cancel else '카드이용',
                         cancel=cancel,card=card,source=f'p{pn}:{ix}')
            issues=collect_row_issues(r,row_error_start,loc,{'이용일':'date','가맹점 소재지':'location','가맹점':'merchant','이용금액':'original_amount','이번달 결제금액':'billed_amount','카드별칭':'card','현지금액':'foreign_amount','적립예정 포인트':'points'})
            for k in ('date','merchant','original_amount','billed_amount'):
                if row.get(k) in (None,''):issue_add(issues,k,'필수값 미판독')
            if month is None:issue_add(issues,'statement_month','청구연월 미확인')
            if any(k in issues for k in ('original_amount','billed_amount')):
                issue_add(issues,'cancel','취소 여부 근거 미확인');issue_add(issues,'type','거래 구분 근거 미확인')
            blanks=optional_evidence(r,row,issues,tab,y,cols,c,loc,{'card':'card','location':'location','foreign_amount':'fx','points':'point'},.0054)
            # This KB layout has no separate monthly principal/fee/installment columns.
            blanks.extend(['billed_principal','fee','installment','installment_months','installment_round'])
            row['field_issues']=issues;row['confirmed_blank_fields']=blanks
            rows.append(row)
        count_text=tight(tjoin(z for z in nearby(ts,tot['y'],.0055) if z['x']<.35))
        mc=re.search(r'합계([\d,]+)건',count_text)
        check(r,label+' 이용건수',amount(mc[1]) if mc else None,len(rows),'rows',pn)
        for key,col,nam in [('original_amount','orig','이용금액'),('billed_amount','pay','이번달 결제금액')]:
            ex=field(r,xs[-1][col],label+' 합계 '+nam,won_amount,required=True)
            check(r,label+' '+nam,ex,verified_sum(rows,key,strict=tab.img is not None),key,pn)
        # Independently establish row IDs from source pixels in each lane.
        # Token-only diagnostic parses retain existing behavior; they never
        # receive physical proof and the Rust mandatory gate blocks export.
        witness=None;adj_witness=[];adjrows=[];adj_end=None
        r['physical_required_pages'].append(pn)
        subtotals=cluster([z['y'] for z in ts if head['y']<z['y']<tot['y'] and z['x']<.35
                           and re.fullmatch(r'(?:카드별)?소계(?:[0-9,]+건)?',tight(z['t']))],.005)
        if tab.img is not None:
            if len(subtotals)<=1 and tab.img.shape==(p['height'],p['width']):
                witness=inventory(tab,cols,head['y']+.005,tot['y']-.0085,ys,
                    ('date','merchant','orig','pay'),('fx','point'),subtotals[0] if subtotals else None)
            if not total_boundary(tab,cols,tot['y'],('orig','pay')):witness=None
            if witness is None:error(r,label+' 거래 독립 원문 물리행 1:1 대응 미확정')
        # Non-included refund/adjustment table is supplementary evidence only.

        # Never add it again to either transaction population or monetary sums.
        adjust_head=[z for z in ts if z['y']>tot['y'] and '처리결과' in tight(z['t'])]
        if len(adjust_head)>1:error(r,label+' 별도조정 표머리 중복')
        if adjust_head:
            ay=adjust_head[0]['y']
            tails=[z for z in totals if z['y']>ay]
            if len(tails)!=1:error(r,label+' 별도조정 합계 없음 또는 중복')
            else:
                az=min(tails,key=lambda z:z['y']);adj_end=az['y']
                acols={k:(a+dx,b+dx) for k,(a,b) in {'card':(.056,.129),'date':(.183,.239),'merchant':(.243,.46),'orig':(.465,.576),'type':(.584,.695),'processed':(.700,.752),'adj':(.755,.867),'result':(.871,.956)}.items()}
                aylist=tab.centers(*acols['date'],ay+.008,az['y']-.005,.0048)
                acell=tab.cells(aylist+[az['y']],acols,.0054); adjrows=[]
                def adt(s):
                    m=re.fullmatch(r'(\d{2})(\d{2})(\d{2})',tight(s))
                    return iso('20'+m[1],m[2],m[3]) if m else None
                for j,ce in enumerate(acell[:-1],1):
                    pre=f'{label} 별도조정 {j}행';row_error_start=len(r['errors'])
                    d=field(r,ce['date'],pre+' 이용일',adt,True); pd=field(r,ce['processed'],pre+' 처리일',adt,True)
                    oa=field(r,ce['orig'],pre+' 이용금액',won_amount,required=True); pa=field(r,ce['adj'],pre+' 처리금액',won_amount,required=True)
                    card=field(r,ce['card'],pre+' 카드별칭',tight)
                    if card and not re.fullmatch(r'[가-힣A-Za-z]+[0-9*]{1,4}',card):
                        error(r,pre+' 카드별칭 형식 미확인');card=None
                    row=dict(page=pn,statement_month=month,date=d,merchant=name_field(r,ce['merchant'],pre+' 가맹점') or '',card=card,original_amount=oa,billed_principal=None,billed_amount=None,fee=None,installment=None,type=field(r,ce['type'],pre+' 조정 유형',tight,True) or '별도조정',process_amount=pa,process_date=pd,process_result=field(r,ce['result'],pre+' 처리 결과',tight),source=f'p{pn}:adj{j}')
                    issues=collect_row_issues(r,row_error_start,pre,{'이용일':'date','가맹점':'merchant','이용금액':'original_amount','처리일':'process_date','처리금액':'process_amount','카드별칭':'card','조정 유형':'type','처리 결과':'process_result'})
                    for k in ('date','merchant','original_amount','process_date','process_amount'):
                        if row.get(k) in (None,''):issue_add(issues,k,'필수값 미판독')
                    blanks=optional_evidence(r,row,issues,tab,aylist[j-1],acols,ce,pre,{'card':'card','process_result':'result'},.0054)
                    blanks.extend(['billed_principal','fee','billed_amount','installment','installment_months','installment_round'])
                    row['field_issues']=issues;row['confirmed_blank_fields']=blanks;adjrows.append(row)
                atxt=tight(tjoin(z for z in nearby(ts,az['y'],.0055) if z['x']<.40))
                anum=re.search(r'합계([\d,]+)건',atxt)
                check(r,label+' 별도조정 건수',amount(anum[1]) if anum else None,len(adjrows),'adjustment_rows',pn)
                for key,col in [('original_amount','orig'),('process_amount','adj')]:
                    ex=field(r,acell[-1][col],label+' 별도조정 합계',won_amount,required=True)
                    check(r,label+' 별도조정 '+('이용금액' if col=='orig' else '처리금액'),ex,verified_sum(adjrows,key,strict=tab.img is not None),'adjustment_'+key,pn)
                r.setdefault('adjustments',[]).extend(adjrows)
                if tab.img is not None:
                    adj_witness=inventory(tab,acols,ay+.005,az['y']-.0085,aylist,
                        ('date','merchant','orig','adj','processed'),())
                    if not total_boundary(tab,acols,az['y'],('orig','adj')):adj_witness=None
                    if adj_witness is None:error(r,label+' 별도조정 독립 원문 물리행 1:1 대응 미확정')

        elif '미포함' in tight(tjoin(z for z in ts if z['y']>tot['y'])):error(r,label+' 별도조정 표 위치 미확인')
        if tab.img is not None:
            # Extra grand totals or tables outside the independently bounded
            # single transaction/adjustment population are not accepted.
            if len(totals)!=(2 if adjust_head else 1):
                error(r,label+' 중복 또는 추가 합계 원문 범위 미확정');witness=None
            titles=[z['y'] for z in ts if tot['y']<z['y'] and adjust_head and z['y']<adjust_head[0]['y'] and '미포함' in tight(z['t'])]
            stop=min([adjust_head[0]['y']-.012]+[y-.0085 for y in titles]) if adjust_head else .87
            if (trailing_ink(tab,cols,tot['y']+.0085,stop,('date','merchant','orig','pay'))
                    or (adjust_head and trailing_ink(tab,cols,stop,adjust_head[0]['y']-.0085,('orig','pay')))):
                error(r,label+' 거래 합계 뒤 원문 금액 행 미확정');witness=None
            if adj_end is not None and trailing_ink(tab,acols,adj_end+.0085,.87,('date','processed','merchant','orig','adj')):
                error(r,label+' 별도조정 합계 뒤 원문 금액 행 미확정');adj_witness=None
            if witness is not None and adj_witness is not None and len(witness)==len(rows) and len(adj_witness)==len(adjrows):
                ids=[f'{pn}:kb:{y}' for y in witness];aids=[f'{pn}:kb:{y}' for y in adj_witness]
                if len(set(ids+aids))!=len(ids)+len(aids):error(r,label+' 중복 물리행 원문 증거')
                else:
                    for row,id in zip(rows,ids):row['physical_row_id']=id
                    for row,id in zip(adjrows,aids):row['physical_row_id']=id
                    r['physical_pages'].append(dict(page=pn,row_ids=ids,adjustment_row_ids=aids))
        tail=tight(tjoin(z for z in ts if z['y']>.87))
        counters=re.findall(r'[\[(](\d{1,3})/(\d{1,3})[\])]?(?:PAGE|페이지)',tail,re.I)
        if counters:
            if len(counters)!=1 or tuple(map(int,counters[0]))!=(pn,len(doc['pages'])):error(r,label+' 인쇄 쪽수와 PDF 쪽수가 달라 전체 명세서 미확인')
        elif any(s in tail for s in ('다음페이지','이어집니다')):error(r,label+' 다음 쪽 존재 여부 미확인')
        else:error(r,label+' 인쇄된 쪽수/문서 끝 미확인')
        r['rows']+=rows;r['covered_pages'].append(pn)
    duplicate_pages(r)
    if not r['rows']:error(r,'판독된 거래행 없음')
    return r
