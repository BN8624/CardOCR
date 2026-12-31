"""Samsung alternate printed table geometry, anchored to actual header/totals.
Nothing here derives row counts from expected amounts or a fixture. The old
fixed-seven-rule layout remains available for ambiguous legacy pages.
"""
from __future__ import annotations
import re
import unicodedata
from difflib import SequenceMatcher
from statistics import median
import numpy as np
import cv2

N=1040
# Header centres relative to the established Samsung column proportions.
HEADINGS={
    'date':(('이용일','이용일자'),.0245),
    'card':(('이용카드','이용카드번호'),.082),
    'original':(('이용금액',),.381),
    'sale':(('할부가격',),.4545),
    'principal':(('원금','결제원금','당월원금'),.573),
    'fee':(('수수료','할부수수료'),.649),
    'balance':(('남은금액','결제후남은금액','결제후잔액'),.716),
}

def fold(x):
    return ''.join(unicodedata.normalize('NFKC',str(x)).split())

def band_runs(ys,gap=2):
    groups=[]
    for y in ys:
        if groups and y-groups[-1][-1]<=gap:groups[-1].append(y)
        else:groups.append([y])
    return groups

def line_runs(tokens,tol=5):
    """Group nearby OCR boxes without allowing gaps to concatenate unrelated text."""
    groups=[]
    for t,b in sorted(tokens,key=lambda v:((v[1][1]+v[1][3])*0.5,v[1][0])):
        y=(b[1]+b[3])*.5
        if groups and abs(y-median((x[1][1]+x[1][3])*.5 for x in groups[-1]))<=tol:
            groups[-1].append((t,b))
        else:groups.append([(t,b)])
    for rr in groups:
        row=sorted(rr,key=lambda v:v[1][0]);runs=[]
        for t,b in row:
            if runs and b[0]-runs[-1][-1][1][2]<=max(7,(b[3]-b[1])*.85):
                runs[-1].append((t,b))
            else:runs.append([(t,b)])
        for run in runs:
            yield ''.join(t for t,_ in run),(min(b[0] for _,b in run),min(b[1] for _,b in run),max(b[2] for _,b in run),max(b[3] for _,b in run))

def header_fit(tokens,h):
    dates=[b for t,b in tokens if t in HEADINGS['date'][0] and .025*N<b[0]<.16*N and b[1]<.20*h]
    if not dates:raise ValueError('이용일 머리글 없음')
    y=min((b[1]+b[3])/2 for b in dates)
    candidates=[]
    for key,(labels,frac) in HEADINGS.items():
        q=[b for t,b in tokens if t in labels and abs((b[1]+b[3])/2-y)<=25
           and abs((b[0]+b[2])/2-(.055+.9*frac)*N)<=.09*N]
        if len(q)==1:candidates.append((key,frac,q[0]))
    names={k for k,_,_ in candidates}
    if not {'date','principal','card','original'}<=names or len(candidates)<5:
        raise ValueError('서로 다른 열 머리글 근거 부족')
    x=np.array([f for _,f,_ in candidates]);v=np.array([(b[0]+b[2])/2 for _,_,b in candidates])
    span,left=np.polyfit(x,v,1)
    if not (810<span<985 and .015*N<left<.14*N and left+span<=N+2
            and np.max(np.abs(v-(left+span*x)))<=9):
        raise ValueError('인쇄 열 위치 충돌')
    return float(left),float(span),[b for _,_,b in candidates]

def subtotal_labels(tokens,header_bottom,left,span):
    # Restrict to the actual subtotal label column; footer is not table data.
    tt=[(t,b) for t,b in tokens if left+.08*span<=b[0]<left+.36*span
        and b[1]>=header_bottom-5 and b[2]<=left+.41*span]
    out=[]
    for text,b in line_runs(tt):
        if text=='이용금액합계':name='total'
        elif text=='일시불합계':name='normal_total'
        elif (text=='할부합계' or (text.endswith('부합계') and len(text)==4
              and SequenceMatcher(None,text,'할부합계').ratio()>=.75)):
            # The independent installment cells must still corroborate the
            # group; a fuzzy heading alone never validates amounts.
            name='inst_total'
        else:continue
        out.append((name,b))
    totals=[b for n,b in out if n=='total']
    if len(totals)!=1:raise ValueError('이용금액합계 위치 중복/누락')
    end=totals[0][3]
    out=sorted([(n,b) for n,b in out if b[3]<=end+1],key=lambda v:v[1][1])
    names=[n for n,_ in out]
    if names not in (['normal_total','total'],['inst_total','total'],['normal_total','inst_total','total']):
        raise ValueError('일시불/할부 소계 순서 또는 범위 불명확')
    return out

def deskew(gray,left,span,y0,y1):
    h,w=gray.shape;bw=(gray<205).astype('uint8')
    l,r=max(0,round(left)-3),min(w,round(left+span)+3)
    def mat(s):return np.float32([[1,0,0],[-s,1,0]])
    def quality(s):
        x=cv2.warpAffine(bw,mat(s),(w,h),flags=cv2.INTER_NEAREST)[max(0,y0-6):min(h,y1+7),l:r]
        p=cv2.morphologyEx(x,cv2.MORPH_OPEN,np.ones((1,25),np.uint8)).sum(1)
        return np.sort(p)[-8:].sum()
    coarse=max(np.arange(-.035,.0351,.0025),key=quality)
    slope=float(max(np.arange(coarse-.0025,coarse+.0026,.00025),key=quality))
    if abs(slope)>.035:raise ValueError('표 기울기 범위 미확정')
    return cv2.warpAffine(gray,mat(slope),(w,h),flags=cv2.INTER_LINEAR,borderValue=255),slope

def physical_bands(gray,l,r,lo,hi,threshold,exclude):
    l,r=int(round(l)),int(round(r));lo,hi=max(0,int(round(lo))),min(gray.shape[0],int(round(hi)))
    if not (0<=l<r<=gray.shape[1] and lo<hi):return []
    signal=(gray[lo:hi,l:r]<threshold).sum(1)
    ys=[lo+i for i,v in enumerate(signal) if v>=max(2,round((r-l)*.045)) and lo+i not in exclude]
    # Do not join separate lines across a visibly removed boundary.
    return [(float(median(g)),g[0],g[-1]) for g in band_runs(ys,2) if len(g)>=3]

class AnchorEvidenceConflict(ValueError):
    """Explicit ROI exists but the physical candidate evidence conflicts."""
    def __init__(self,message,evidence=()):
        super().__init__(message)
        self.evidence=tuple(evidence)


def row_pairs(gray,left,span,lo,hi,labels,threshold,exclude):
    # Independently retain both lanes, including unmatched glyph bands.
    # A weaker threshold cannot erase a real orphan visible in another.
    dates=physical_bands(gray,left+.004*span,left+.052*span,lo,hi,threshold,exclude)
    money=physical_bands(gray,left+.534*span,left+.612*span,lo,hi,threshold,exclude)
    used=set();tot=[];labels_ok=True
    for name,y in labels:
        hits=[j for j,v in enumerate(money) if abs(v[0]-y)<=5 and j not in used]
        if len(hits)!=1:
            labels_ok=False
            used.update(hits)
            continue
        j=hits[0];used.add(j);tot.append((name,money[j][0]))
    pairs=[];orphans=[]
    for a,_,_ in dates:
        hits=[j for j,v in enumerate(money) if abs(v[0]-a)<=3 and j not in used]
        if len(hits)!=1:
            orphans.append(('date',a));continue
        j=hits[0];used.add(j);pairs.append((a+money[j][0])*0.5)
    orphans.extend(('principal',v[0]) for j,v in enumerate(money) if j not in used)
    spacing_ok=bool(pairs) and all(abs(a-b)>=11 for a,b in zip(sorted(pairs),sorted(pairs)[1:]))
    return dict(pairs=pairs,totals=tot,orphans=orphans,labels_ok=labels_ok,
                spacing_ok=spacing_ok,valid=labels_ok and spacing_ok and not orphans)


def discover(page,im):
    """Return old-grid compatible rectified coordinates plus independent row proof."""
    H,W=im.shape;f=N/W
    gray=cv2.resize(im,(N,round(H*f)),interpolation=cv2.INTER_AREA);h=gray.shape[0]
    tokens=[]
    for t in page.get('tokens',[]):
        b=t.get('box')
        if not isinstance(b,(list,tuple)) or len(b)!=4:continue
        if not (0<=b[0]<b[2]<=W and 0<=b[1]<b[3]<=H):continue
        tokens.append((fold(t.get('text','')),tuple(float(v)*f for v in b)))
    left,span,heads=header_fit(tokens,h)
    labels=subtotal_labels(tokens,max(b[3] for b in heads),left,span)
    y0=max(0,round(min(b[1] for b in heads)-18));y1=min(h-1,round(labels[-1][1][3]+18))
    small,slope=deskew(gray,left,span,y0,y1)
    # Actual long rule locations, not footer text; detect only inside anchored ROI.
    m=(small<205).astype('uint8');l,r=max(0,round(left)-8),min(N,round(left+span)+8)
    # The nearest-neighbour *structural* bitmap preserves thin printed
    # rules which grayscale interpolation can weaken. No OCR sees it.
    M=np.float32([[1,0,0],[-slope,1,0]])
    profiles=[]
    for th in (205,225):
        ink=cv2.warpAffine((gray<th).astype('uint8'),M,(N,h),flags=cv2.INTER_NEAREST)
        hm=cv2.morphologyEx(ink,cv2.MORPH_OPEN,np.ones((1,22),np.uint8))
        profiles.append(hm[:,l:r].sum(1))
    prof=np.maximum(*profiles);dark=m[:,l:r].sum(1)
    solid=[]
    for rr in band_runs([j for j in range(max(0,y0-8),min(h,y1+8)) if prof[j]>=.18*span]):
        solid.append(max(rr,key=lambda y:prof[y]))
    def rect_y(b):return (b[1]+b[3])/2-slope*(b[0]+b[2])/2
    hy=max(b[3]-slope*(b[0]+b[2])/2 for b in heads)
    upper=min(b[1]-slope*(b[0]+b[2])/2 for b in heads)
    top=[y for y in solid if 5<=upper-y<=30]
    bottom=[y for y in solid if -3<=y-hy<=10]
    ty=rect_y(labels[-1][1]);end=[y for y in solid if 7<=y-ty<=22]
    if len(top)!=1 or len(bottom)!=1 or len(end)!=1:
        raise ValueError('머리글과 최종합계의 독립 경계선 불명확')
    a,b,g=top[0],bottom[0],end[0]
    if not (a+24<b<g):raise ValueError('표 범위 역전')
    # Avoid interpreting solid/dotted-rule ink as digits, no glyph pixels
    # are removed from the actual cell crop used for recognition.
    excluded=set()
    for y in range(b,g+1):
        if prof[y]>=.18*span or dark[y]>=.32*span:
            excluded.update(range(y-1,y+2))
    anchors=[(name,rect_y(bb)) for name,bb in labels]
    analyses=[]
    for th in (205,165,225):
        q=row_pairs(small,left,span,b+2,g-2,anchors,th,excluded)
        analyses.append((th,q))
    candidates=[(th,q) for th,q in analyses if q['valid']]
    partial=[(th,q) for th,q in analyses if q['labels_ok'] and q['spacing_ok']]
    # Keep the best paired inventory available for review; never add an
    # unmatched digit/date fragment as a fabricated transaction.
    if not partial:
        evidence=[float(y) for _,q in analyses for y in q['pairs']]+[float(y) for _,q in analyses for _,y in q['orphans']]
        raise AnchorEvidenceConflict('이용일/원금 독립 물리행 1:1 불일치',evidence)
    th,chosen=(candidates or partial)[0]
    detail,totals=chosen['pairs'],chosen['totals']
    unpaired=[];paired_conflicts=[]
    def represented(y):
        return any(abs(y-v)<=4 for v in detail) or any(abs(y-v)<=5 for _,v in totals)
    for thresh,q in analyses:
        unpaired.extend({'threshold':thresh,'lane':lane,'center':round(y,2)}
                        for lane,y in q['orphans'] if not represented(y))
        paired_conflicts.extend({'threshold':thresh,'center':round(y,2)}
                                for y in q['pairs'] if not represented(y))
    different_valid=any(len(q['pairs'])!=len(detail) or
                        any(abs(x-y)>3 for x,y in zip(q['pairs'],detail))
                        for _,q in candidates)
    ambiguous=not chosen['valid'] or bool(unpaired or paired_conflicts) or different_valid
    sections=[];ordered=[];last=b
    for name,yy in totals:
        rr=[v for v in detail if last<v<yy]
        if name=='total':
            if rr:raise ValueError('소계 뒤 독립 거래행')
        else:
            if not rr:raise ValueError('빈 소계 범위')
            kind=name.removesuffix('_total');sections.append(kind)
            ordered.extend((kind,v) for v in rr)
        ordered.append((name,yy));last=yy
    if sum(k in ('normal','inst') for k,_ in ordered)!=len(detail):
        raise ValueError('독립 거래행 구역 분류 실패')
    ys=[v for _,v in ordered]
    if any(v-u<11 for u,v in zip(ys,ys[1:])):raise ValueError('상세행/합계 경계 중첩')
    edges=[float(b),*[(u+v)*.5 for u,v in zip(ys,ys[1:])],float(g)]
    groups=[(name,(edges[j],edges[j+1])) for j,(name,_) in enumerate(ordered)]
    scale=W/N
    matrix=np.float32([[1,0,0],[-slope,1,0]])
    full=cv2.warpAffine(im,matrix,(W,H),borderValue=255)
    def box(y0,y1,x0,x1):
        return (round((left+x0*span)*scale),round(y0*scale),round((left+x1*span)*scale),round(y1*scale))
    return dict(full=full,box=box,a=a,b=b,g=g,groups=groups,slope=slope,
                sections=sections,left=left,span=span,small=small,tokens=tokens,
                diagnostics={'threshold':th,'row_count':len(detail),'valid_thresholds':[x for x,_ in candidates],
                             'method':'header_total_roi_date_principal_1to1',
                             'matched_centers':[round(v,2) for v in detail],
                             'unpaired_candidates':unpaired,'paired_conflicts':paired_conflicts,
                             'different_valid_candidates':different_valid,'anchor_ambiguous':ambiguous,
                             'threshold_evidence':[
                                 {'threshold':v,'paired_centers':[round(y,2) for y in q['pairs']],
                                  'orphan_bands':[{'lane':k,'center':round(y,2)} for k,y in q['orphans']],
                                  'labels_ok':q['labels_ok'],'spacing_ok':q['spacing_ok'],'valid':q['valid']}
                                 for v,q in analyses]})


def discover_cancel(layout):
    """Separate explicit cancellation-receipt table after the grand total.
    The two side-by-side halves have independent date/amount inventories.
    Never count these rows as billed transactions.
    """
    gray=layout['small'];slope=layout['slope'];g=layout['g']
    left,span=layout['left'],layout['span'];h,w=gray.shape
    tokens=[(t,(b[0],b[1]-slope*(b[0]+b[2])/2,b[2],b[3]-slope*(b[0]+b[2])/2))
            for t,b in layout['tokens']]
    title=[b for t,b in line_runs([(t,b) for t,b in tokens if b[1]>g+3 and b[0]<left+.48*span])
           if t.startswith('취소매출접수내역')]
    if not title:
        # Two explicit column headers after the billed total are evidence
        # of a separate table even if its title was missed by OCR.
        money=[b for t,b in tokens if t=='취소금액' and b[1]>g+3]
        dates=[b for t,b in tokens if t in ('이용일','이용일자') and b[1]>g+3]
        if any(abs(a[1]-d[1])<=10 and a[0]>d[0] for a in money for d in dates):
            return dict(detected=True,rows=[],verified=False,reason='취소금액 별도 표 머리글 확인 필요')
        return dict(detected=False,rows=[],verified=True)
    if len(title)!=1:return dict(detected=True,rows=[],verified=False,reason='취소접수 머리글 중복')
    top=title[0][3]
    header=[(t,b) for t,b in tokens if top-2<b[1]<top+38]
    dates=sorted([b for t,b in header if t in ('이용일','이용일자')],key=lambda b:b[0])
    amounts=sorted([b for t,b in header if t=='취소금액'],key=lambda b:b[0])
    if not (len(dates)==len(amounts) and 1<=len(dates)<=2):
        return dict(detected=True,rows=[],verified=False,reason='취소접수 열 제목 불명확')
    halves=[]
    for d,a in zip(dates,amounts):
        dc=(d[0]+d[2])/2;ac=(a[0]+a[2])/2
        sw=(ac-dc)/.875;sl=dc-.055*sw
        if not (.35*span<sw<1.1*span and 0<=sl<sl+sw<=w+2 and abs(d[1]-a[1])<=7):
            return dict(detected=True,rows=[],verified=False,reason='취소접수 열 위치 불명확')
        halves.append((sl,sw))
    if any(a+b>c+9 for (a,b),(c,e) in zip(halves,halves[1:])):
        return dict(detected=True,rows=[],verified=False,reason='취소접수 좌우 영역 중첩')
    start=round(max(b[3] for b in dates+amounts)+3)
    x0=round(min(a for a,b in halves));x1=min(w,round(max(a+b for a,b in halves)))
    # A solid header rule or faint dotted separator is not a date band.
    dark=(gray[:,x0:x1]<205).sum(1)
    excluded=set()
    for y in range(start,min(h,start+250)):
        if dark[y]>=.35*(x1-x0):excluded.update(range(y-1,y+2))
    foreground=[y for y in range(start,min(h,start+250)) if dark[y]>=max(10,round((x1-x0)*.025)) and y not in excluded]
    if not foreground or foreground[0]>start+16:
        return dict(detected=True,rows=[],verified=False,reason='취소접수 상세행 근거 없음')
    # First clearly separated whitespace after actual foreground is the
    # table end. A large OCR-free gap cannot be filled by inferred rows.
    stop=None
    for a,b in zip(foreground,foreground[1:]):
        if b-a>=17:stop=a+6;break
    if stop is None:
        return dict(detected=True,rows=[],verified=False,reason='취소접수 하단 경계 불명확')
    # If there is an explicit dated extra candidate beyond the first
    # separating gap and before the subsequent notice, do not silently
    # assume that the first block exhausted the cancellation receipt.
    for sl,sw in halves:
        date_candidates=[b for t,b in tokens if stop<b[1]<min(h,stop+65)
                         and sl<=b[0]<sl+.115*sw
                         and re.fullmatch(r'(?:(?:19|20)?\d{2}[-./])?\d{1,2}[-./]\d{1,2}',t)]
        amount_candidates=[b for t,b in tokens if stop<b[1]<min(h,stop+65)
                           and sl+.83*sw<=b[0]<sl+sw
                           and re.fullmatch(r'[+-]?\d[\d,]*',t)]
        if any(abs((a[1]+a[3]-b[1]-b[3])/2)<=5
               for a in date_candidates for b in amount_candidates):
            return dict(detected=True,rows=[],verified=False,reason='취소접수 하단 추가 행 후보')
    result=[]
    for i,(sl,sw) in enumerate(halves):
        a=physical_bands(gray,sl+.006*sw,sl+.115*sw,start,stop,205,excluded)
        b=physical_bands(gray,sl+.83*sw,sl+.997*sw,start,stop,205,excluded)
        if not a or len(a)!=len(b) or any(abs(u[0]-v[0])>4 for u,v in zip(a,b)):
            return dict(detected=True,rows=[],verified=False,reason='취소접수 이용일/취소금액 물리행 불일치')
        centers=[(u[0]+v[0])*.5 for u,v in zip(a,b)]
        edges=[float(start),*[(u+v)*.5 for u,v in zip(centers,centers[1:])],float(stop)]
        for j,y in enumerate(centers):
            result.append({'left':sl,'span':sw,'y0':edges[j],'y1':edges[j+1],
                           'row_id':f'cancel:{i}:{y:.3f}'})
    return dict(detected=True,rows=result,verified=True)


def cancellation_hint(page):
    # Used on the legacy fallback so an explicit separately labelled
    # receipt table cannot silently disappear merely because ROI failed.
    tokens=[(fold(t.get('text','')),t['box']) for t in page.get('tokens',[])
            if isinstance(t.get('box'),(list,tuple)) and len(t['box'])==4]
    scale=N/max(1,page.get('width',N))
    tokens=[(t,tuple(float(x)*scale for x in b)) for t,b in tokens]
    if any(t.startswith('취소매출접수내역') for t,_ in line_runs(tokens)):return True
    money=[b for t,b in tokens if t=='취소금액']
    dates=[b for t,b in tokens if t in ('이용일','이용일자')]
    return any(abs(a[1]-d[1])<=10 and a[0]>d[0] for a in money for d in dates)


def legacy_anchor_conflict(legacy_groups,anchored):
    """A legacy dot-witness inventory may legitimately include ancillary
    rows lacking a date/amount. Only strong added/mis-grouped anchor evidence
    outside its existing physical intervals blocks normal legacy output.
    """
    rows=[(name,lo,hi) for name,(lo,hi) in legacy_groups if name in ('normal','inst')]
    if not rows:return True
    claimed=set()
    names=[name for name,_ in anchored['groups'] if name in ('normal','inst')]
    centers=anchored['diagnostics']['matched_centers']
    if len(names)!=len(centers):return True
    for name,y in zip(names,centers):
        matches=[i for i,(k,a,b) in enumerate(rows) if k==name and a-3<=y<=b+3 and abs((a+b)/2-y)<=6]
        if len(matches)!=1 or matches[0] in claimed:return True
        claimed.add(matches[0])
    diag=anchored['diagnostics']
    for item in diag.get('unpaired_candidates',[])+diag.get('paired_conflicts',[]):
        y=item['center']
        if not any(a-3<=y<=b+3 and abs((a+b)/2-y)<=6 for _,a,b in rows):return True
    return False
