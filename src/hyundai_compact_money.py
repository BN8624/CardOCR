"""Independent physical and exact signed-cell evidence for Hyundai compact A.
The two recovered monetary columns are source cells, not estimates. Nothing
in this module upgrades the compact layout from its diagnostic/review status.
"""
from __future__ import annotations
import math,re,unicodedata
from statistics import median
from card_table import page_tokens, tight,cluster

_FIELDS=('original_amount','billed_principal')
_DIAGNOSTIC='압축형 원본 셀 독립 재판독 미완'
_NUM=re.compile(r'^[+-]?(?:0|[1-9]\d*|[1-9]\d{0,2}(?:,\d{3})+)$',re.ASCII)
_SUMMARY=re.compile(r'^(?:(?:일시불(?:[/·]할부)?|할부|국내이용|해외이용|카드이용|구매|이용|청구할인|할인))?(?:총합계|소계|합계|총계)(?:[:：]?\(?\d+건\)?)?$')
_DATE=re.compile(r'^(?:20\d{2}[./-])?\d{1,2}[./-]\d{1,2}(?!\d)')
_TOL=.0045

def signed(s):
    v=unicodedata.normalize('NFKC',str(s)).strip().replace('−','-').replace('–','-')
    if not _NUM.fullmatch(v):return None
    sign=v[0] if v[0] in '+-' else ''
    return int(v.replace(',','')),sign

def lanes(g,tokens=None,ys=None):
    """Layout header first, then source-token ownership envelopes.
    Original and principal value columns are right aligned; the label's
    bounding box alone may end before the last printed digit.
    """
    edge=lambda a,b:(g[a]['x1']+g[b]['x0'])/2
    cuts=(max(0,g['left']['x0']-.025),edge('left','merchant'),edge('merchant','original'),
          edge('original','rate'),edge('benefit','principal'),edge('principal','right'))
    if not all(0<=a<b<=1 for a,b in zip(cuts,cuts[1:])):return None
    out={'date':(cuts[0],cuts[1]),'merchant':(cuts[1],cuts[2]),
         'original_amount':(cuts[2],cuts[3]),'billed_principal':(cuts[4],cuts[5])}
    if tokens is not None and ys is not None:
        olo=g['original']['x0']-.015
        ohi=min(g['original']['x0']+.062,g['original']['x1']+.015)
        for k,lo,hi,guardlo,guardhi in (
            ('original_amount',olo,ohi,cuts[2],edge('rate','benefit')),
            ('billed_principal',cuts[4],cuts[5],edge('rate','benefit'),min(1,g['right']['x1']))):
            observed=[t for t in tokens if lo<=t['x']<hi and signed(t['t']) is not None
                      and any(abs(t['y']-y)<_TOL for y in ys)]
            if observed:
                L=max(guardlo,min(t['x0'] for t in observed)-.004)
                R=min(guardhi,max(t['x1'] for t in observed)+.004)
                if L<R and all(L<=t['x0']<t['x1']<=R for t in observed):out[k]=(L,R)
    return out

def source_cell_lanes(headers, adaptive):
    """The adaptive OCR envelope locates digits, not the physical cell.

    Never let a token-derived narrowing hide original ink in the surrounding
    printed column. A layout extending beyond a header midpoint must retain
    that extension too. Adjacent-column ambiguity therefore blocks this cell
    instead of clipping a possible sign or digit.
    """
    return {k:(min(headers[k][0],adaptive[k][0]),max(headers[k][1],adaptive[k][1]))
            for k in _FIELDS}


def ink_centers(image,col,top,end):
    """Independently count physical text-height bands, not OCR row guesses."""
    import cv2,numpy as np
    h,w=image.shape;lo,hi=col
    a,b=max(0,round(top*h)),min(h,round(end*h));x1,x2=round(lo*w),round(hi*w)
    z=(image[a:b,x1:x2]<165).astype('uint8')
    if not z.size or z.shape[1]<8:return []
    # Remove long rules only for row geometry; the actual OCR crop below
    # uses every original pixel without that preprocessing.
    rule=cv2.morphologyEx(z,cv2.MORPH_OPEN,np.ones((1,max(8,round(z.shape[1]*.63))),np.uint8))
    z=cv2.subtract(z,rule)
    v=(z.sum(1)>=max(2,round(z.shape[1]*.027))).astype('uint8')[:,None]
    v=cv2.morphologyEx(v,cv2.MORPH_CLOSE,np.ones((max(2,round(h*.0012)),1),np.uint8)).ravel()
    spans=np.flatnonzero(np.diff(np.r_[0,v,0])).reshape(-1,2)
    return [(a+(lo+hi)/2)/h for lo,hi in spans if h*.0025<=hi-lo<=h*.018]

def summary_rows(ts,cols,baseline,end):
    """Explicit source summary label, never a dated merchant containing 소계."""
    upper=cols['original_amount'][0]
    marks=[]
    for t in ts:
        y=t['y']
        if not (baseline+.008<y<end+.01 and t['x']<upper and _SUMMARY.fullmatch(tight(t['t'])) and .85<=t['s']<=1):continue
        if any(cols['date'][0]<=v['x']<cols['date'][1] and abs(v['y']-y)<_TOL and _DATE.match(tight(v['t'])) for v in ts):continue
        marks.append(y)
    return cluster(marks,.004)

def mark_kind(ts,cols,y):
    labels=[tight(t['t']) for t in ts if abs(t['y']-y)<_TOL and t['x']<cols['original_amount'][0]
            and _SUMMARY.fullmatch(tight(t['t'])) and .85<=t['s']<=1]
    if len(labels)!=1:return None
    v=labels[0]
    if v.startswith('청구할인') or v.startswith('할인'):return 'adjustment'
    if v.startswith('총'):return 'grand'
    # A separately OCR-detected exact adjacent "청구할인" label still
    # identifies the same subtotal. No merchant-name substring heuristic.
    if v.startswith('소계') or v.startswith('합계'):
        label_tokens=[t for t in ts if abs(t['y']-y)<_TOL and t['x']<cols['original_amount'][0] and tight(t['t'])==v]
        if len(label_tokens)==1:
            x0=label_tokens[0]['x0']
            if any(tight(t['t'])=='청구할인' and .85<=t['s']<=1 and abs(t['y']-y)<_TOL
                   and 0<=x0-t['x1']<=.08 for t in ts):return 'adjustment'
    return 'purchase'

def physical_blank(image,col,y,neighbors,date_col=None):
    import numpy as np
    h,w=image.shape;nearest=min([abs(y-z) for z in neighbors if abs(y-z)>.001]+[.025])
    half=min(.0068,nearest*.42)
    lo,hi=col
    top,bottom=round((y-half)*h),round((y+half)*h)
    x=image[top:bottom,round(lo*w):round(hi*w)]
    if date_col is None:return micro_blank(x)
    # An amount glyph belongs to the date's physical text band. In its
    # central band a tiny aligned chain could be a faint sign, so reject
    # it. Outside that band only isolated near-white micro-specks may be
    # present anywhere; no dark or meaningful component is ignored.
    dl,dr=date_col;ink=image[top:bottom,round(dl*w):round(dr*w)]<165
    yy=np.flatnonzero(ink.sum(1)>=2) if ink.size else []
    if not len(yy) or not micro_blank(x,aligned=False):return False
    margin=max(2,round(h*.0012))
    return micro_blank(x[max(0,int(yy[0])-margin):min(x.shape[0],int(yy[-1])+1+margin)])

def micro_blank(raw,aligned=True):
    # Permit only physically tiny light specks, never a meaningful faint
    # component or a collection of fragments forming a stroke. No erasing.
    import cv2,numpy as np
    if not raw.size or (raw<165).any():return False
    stats=cv2.connectedComponentsWithStats((raw<245).astype('uint8'),8)[2][1:]
    if any(c[2]>2 or c[3]>2 or c[4]>2 for c in stats):return False
    if not aligned:return True
    for a in stats:
        band=[b for b in stats if abs((a[1]+a[3]/2)-(b[1]+b[3]/2))<=2 and abs(a[0]-b[0])<=12]
        if len(band)>=2 and max(int(b[0]+b[2]) for b in band)-min(int(b[0]) for b in band)>=4:return False
    return True

def adjustment_candidate(row,positions,y,image,cols,source_cols,neighbors):
    # Explicit separate M-point-use description, no printed amount ink in
    # either original/principal cell and no numerical candidate. Not a
    # generic "missing amount means adjustment" rule.
    label=tight(row.get('merchant') or '')
    if not label.endswith('M포인트사용'):
        return False
    return (all(row.get(k) is None and matching(positions[k],y) is None
                and physical_blank(image,source_cols[k],y,neighbors,cols['date']) for k in _FIELDS)
            and matching(positions['merchant'],y) is not None)

def matching(positions,y,tol=_TOL):
    found=[x for x in positions if abs(x-y)<=tol]
    return found[0] if len(found)==1 else None

def exact_inventory(positions,ys):
    if len(positions)!=len(ys):return False
    got=[matching(positions,y) for y in ys]
    return None not in got and len(set(got))==len(ys) and got==sorted(got)

def crop_box(image,tokens,y,col,neighbors):
    """Cell ROI with complete raw ink ownership by one primary OCR token.
    No stroke, separator, punctuation or sign is erased to force agreement.
    """
    import cv2,numpy as np
    h,w=image.shape
    nearest=min([abs(y-z) for z in neighbors if abs(y-z)>.001]+[.025])
    half=min(.0068,nearest*.42)
    if half<.003:return None
    lo,hi=col;L,R=round(lo*w),round(hi*w);T,B=round((y-half)*h),round((y+half)*h)
    if not(0<=L<R<=w and 0<=T<B<=h):return None
    owners=[v for v in tokens if lo<=v['x']<hi and abs(v['y']-y)<half]
    if len(owners)!=1:return None
    owner=owners[0];rawtext=owner['t'];v=signed(rawtext)
    if v is None or not(.85<=owner['s']<=1):return None
    a,b,c,d=(owner['x0']*w,owner['y0']*h,owner['x1']*w,owner['y1']*h)
    if not(L<=a<c<=R and T<=b<d<=B):return None
    for t in tokens:
        if t is owner:continue
        x0,x1=round(t['x0']*w),round(t['x1']*w);y0,y1=round(t['y0']*h),round(t['y1']*h)
        il,ir,it,ib=max(L,x0),min(R,x1),max(T,y0),min(B,y1)
        if il<ir and it<ib and (image[it:ib,il:ir]<235).any():return None
    raw=image[T:B,L:R].copy()
    yy,xx=np.where(raw<205)
    if not len(xx):return None
    xl,xr,yt,yb=int(xx.min()),int(xx.max()+1),int(yy.min()),int(yy.max()+1)
    if min(xl,yt,R-L-xr,B-T-yb)<2:return None
    margin=max(2,round(min(w,h)*.0015))
    if xl+L<a-margin or xr+L>c+margin or yt+T<b-margin or yb+T>d+margin:return None
    ax,bx=max(0,math.floor(a-L-margin)),min(raw.shape[1],math.ceil(c-L+margin))
    ay,by=max(0,math.floor(b-T-margin)),min(raw.shape[0],math.ceil(d-T+margin))
    if any(not micro_blank(v,aligned=False) for v in (raw[:ay],raw[by:]) if v.size):return None
    if any(not micro_blank(v) for v in (raw[ay:by,:ax],raw[ay:by,bx:]) if v.size):return None
    # Keep all faint outer marks in the cropped cell with white margin.
    yy,xx=np.where(raw<245)
    if not len(xx):return None
    pad=max(2,round(h*.0007))
    cropped=raw[max(0,int(yy.min())-pad):min(raw.shape[0],int(yy.max()+1)+pad),
                max(0,int(xx.min())-pad):min(raw.shape[1],int(xx.max()+1)+pad)].copy()
    if np.count_nonzero(cropped<245)!=len(xx) or not sign_proof(cropped,v[1]):return None
    return v,cv2.cvtColor(cropped,cv2.COLOR_GRAY2BGR)

def sign_proof(raw,sign):
    """A possible leading detached dash must never disappear as a positive.
    An unproved printed minus is not promoted; other glyphs stay untouched.
    """
    import cv2,numpy as np
    minus=[]
    for th in (165,205,235,245):
        z=(raw<th).astype('uint8')
        stats=cv2.connectedComponentsWithStats(z,8)[2][1:]
        comps=sorted((list(map(int,c)) for c in stats if c[4]>=2), key=lambda c:c[0])
        if not comps:return False
        x,y,w,h,area=comps[0];others=[c for c in comps[1:] if c[3]>=3 and c[0]>=x+w]
        ref=max((c[3] for c in others),default=h)
        main=[c for c in others if c[3]>=.75*ref]
        center=y+h/2
        dash=bool(main and w>=max(2,1.4*h) and h<=.35*ref
                  and min(c[1]+.15*c[3] for c in main)<=center<=max(c[1]+.85*c[3] for c in main)
                  and all(c[0]>=x+w for c in others))
        if sign!='-' and dash:return False
        minus.append(dash)
    return sign!='-' or all(minus)

def read_proofs(image,ts,requests,neighbors,reader=None):
    """Request independent page-crop OCR through the existing offline worker."""
    from ocr_worker import make_engine,recognize_crops
    jobs=[];keys=[]
    for key,y,lane in requests:
        proof=crop_box(image,ts,y,lane,neighbors)
        if proof is None:continue
        val,im=proof;jobs.append(im);keys.append((key,val))
    if not jobs:return {}
    reader={} if reader is None else reader
    if 'engine' not in reader:reader['engine']=make_engine(2)
    engine=reader['engine'];reads=[]
    for i in range(0,len(jobs),48):reads.extend(recognize_crops(engine,jobs[i:i+48]))
    if len(reads)!=len(keys):return {}
    return {k:v[0] for (k,v),(s,q) in zip(keys,reads)
            if type(q) in (int,float) and math.isfinite(q) and .90<=q<=1 and signed(s)==v}

def _count(ts,y,cols):
    """A missing printed count need not invent one; a present bad count vetoes."""
    xlimit=cols['original_amount'][0];vals=[];has=False
    row=sorted((t for t in ts if abs(t['y']-y)<=_TOL and t['x']<xlimit),key=lambda t:t['x'])
    for i,t in enumerate(row):
        text=tight(t['t'])
        if '건' in text:
            has=True
            match=re.findall(r'(?<!\d)(\d{1,4})건',text)
            if text=='건' and i:
                p=row[i-1];v=tight(p['t'])
                if re.fullmatch(r'\d{1,4}',v) and .85<=p['s']<=1 and 0<=t['x0']-p['x1']<=.08:match=[v]
            if len(match)!=1 or not .85<=t['s']<=1:return None,False
            vals.append(int(match[0]))
    if not has:return None,True
    return (vals[0],True) if len(vals)==1 else (None,False)

def recover(pg,g,baseline,end,page_rows,result,reader=None):
    # Only use actual matching raster + header geometry. A token-only parse
    # deliberately remains the original compact diagnostic.
    if not pg.get('image_path') or not page_rows:return
    import cv2,numpy as np
    no=pg['page'];ts=page_tokens(pg)
    ys=[row.get('source_y') for row in page_rows]
    if any(type(y) not in (float,int) for y in ys) or len(set(ys))!=len(page_rows) or ys!=sorted(ys):return
    header_cols=lanes(g)
    cols=lanes(g,ts,ys)
    if header_cols is None or cols is None:return
    image=cv2.imdecode(np.fromfile(pg['image_path'],dtype='uint8'),cv2.IMREAD_GRAYSCALE)
    if image is None or image.shape!=(pg['height'],pg['width']):return
    ys=[row.get('source_y') for row in page_rows]
    if any(type(y) not in (float,int) for y in ys) or len(set(ys))!=len(ys) or ys!=sorted(ys):return
    marks=summary_rows(ts,cols,baseline,end)
    if not marks:return
    cols=lanes(g,ts,ys+marks)
    if cols is None:return
    source_cols=source_cell_lanes(header_cols,cols)
    # More than one physical field claiming the same pixels is ambiguous.
    if source_cols['original_amount'][1]>source_cols['billed_principal'][0]:return
    marks=summary_rows(ts,cols,baseline,end)
    if not marks:return
    # Limit to the independently delimited header-to-terminal region. Review
    # remains mandatory for unresolved pages/continuations.
    trailing=[m for m in marks if m>max(ys)+.002]
    if not trailing:return
    top=baseline+.006;bottom=min(end+.006,trailing[-1]+.006,.955)
    if not top<min(ys)<=max(ys)<bottom:return
    positions={k:[z for z in ink_centers(image,col,top,bottom) if not any(abs(z-m)<=_TOL for m in marks)] for k,col in cols.items()}
    # All physical date/card rows and merchant lanes must agree. No orphan
    # amount lines (e.g. date OCR missed) may disappear from the inventory.
    if not exact_inventory(positions['date'],ys):return
    if any(matching(ys,z) is None for k in _FIELDS for z in positions[k]):return
    if any(not all(matching(positions[k],y) is not None for k in _FIELDS)
           and matching(positions['merchant'],y) is None for y in ys):return
    # Rows with date/merchant ink and no amounts remain diagnostic adjustment
    # candidates; never convert their blank into zero.
    physical=[]
    for y in ys:
        pos=matching(positions['date'],y)
        key=f'{no}:compact:{round(pos*pg["height"])}'
        physical.append(key)
    if len(set(physical))!=len(page_rows):return
    result.setdefault('physical_required_pages',[]).append(no)
    result.setdefault('physical_pages',[]).append(dict(page=no,row_ids=physical))
    for row,key in zip(page_rows,physical):row['physical_row_id']=key

    neighbors=sorted(ys+marks);requests=[];groups=[];lower=top
    for ordinal,mark in enumerate(marks,1):
        ids=[i for i,y in enumerate(ys) if lower<=y<mark-.003]
        lower=mark+.003
        if not ids or mark_kind(ts,cols,mark) not in ('purchase','grand'):continue
        nonp=[i for i in ids if adjustment_candidate(page_rows[i],positions,ys[i],image,cols,source_cols,neighbors)]
        if nonp:
            # Adjustment rows may be printed *inside* the purchase table.
            # Exclusion requires a separate explicit discount subtotal with
            # matching printed count, not a blank amount alone.
            next_marks=marks[ordinal:]
            adjustment_marks=[]
            for upcoming in next_marks:
                kind=mark_kind(ts,cols,upcoming)
                if kind=='grand' or any(mark<y<upcoming for y in ys):break
                if kind=='adjustment':adjustment_marks.append(upcoming)
            if len(adjustment_marks)!=1:continue
            adj_count,adj_valid=_count(ts,adjustment_marks[0],cols)
            if not adj_valid or adj_count!=len(nonp):continue
            ids=[i for i in ids if i not in nonp]
        if not ids:continue
        gy=[ys[i] for i in ids]
        # The printed purchase subtotal controls principal. Independently
        # missing original-amount ink is not grounds to erase a principal:
        # that source field alone stays unresolved. Orphan amount ink was
        # already rejected at page inventory level.
        if not exact_inventory([p for p in positions['billed_principal'] if gy[0]-_TOL<=p<=gy[-1]+_TOL],gy):continue
        count,valid=_count(ts,mark,cols)
        if not valid or count is None or count!=len(ids):continue
        for i in ids:
            for k in _FIELDS:requests.append(((i,k),ys[i],source_cols[k]))
        key=('summary',ordinal)
        requests.append((key,mark,source_cols['billed_principal']))
        groups.append((ordinal,ids,key,count,nonp))
    if not requests:return
    excluded=[i for _,_,_,_,nonp in groups for i in nonp]
    all_purchase=[i for _,ids,_,_,_ in groups for i in ids]
    grand_key=None;grand_count=None
    if excluded:
        # A page-local purchase grand total must independently account for
        # all purchases, while the explicit discount count accounts for the
        # preserved non-monetary rows. Never silently omit a malformed row.
        grands=[m for m in marks if mark_kind(ts,cols,m)=='grand' and m>max(ys)]
        if len(grands)!=1 or sorted(all_purchase+excluded)!=list(range(len(page_rows))):return
        grand=grands[0];grand_count,ok=_count(ts,grand,cols)
        if not ok or grand_count!=len(all_purchase):return
        grand_key=('grand',no);requests.append((grand_key,grand,source_cols['billed_principal']))
    proved=read_proofs(image,ts,requests,neighbors,reader)
    accepted=[];accepted_amounts=[]
    for ordinal,ids,key,count,nonp in groups:
        expected=proved.get(key)
        if expected is None:continue
        # Compare every direct row read against its existing source candidate.
        # The subtotal is a scope check, never a way to solve a digit.
        def proven(i,k):
            return ((i,k) in proved and page_rows[i].get(k)==proved[i,k]
                    and page_rows[i].get('field_issues',{}).get(k)==[_DIAGNOSTIC])
        if not all(proven(i,'billed_principal') for i in ids):continue
        actual=sum(proved[i,'billed_principal'] for i in ids)
        if actual!=expected:continue
        accepted.append((ordinal,ids,key,count));accepted_amounts.append(actual)
    if grand_key is not None:
        if len(accepted)!=len(groups) or grand_key not in proved or sum(accepted_amounts)!=proved[grand_key]:return
    for (ordinal,ids,key,count),actual in zip(accepted,accepted_amounts):
        expected=proved[key]
        def proven(i,k):
            return ((i,k) in proved and page_rows[i].get(k)==proved[i,k]
                    and page_rows[i].get('field_issues',{}).get(k)==[_DIAGNOSTIC])
        scope=f'HYUNDAI:compact:{no}:purchase:{ordinal}'
        for i in ids:
            row=page_rows[i];row['statement_scope']=scope
            for k in _FIELDS:
                if proven(i,k):
                    row['field_issues'].pop(k,None)
                    if k not in row.setdefault('confirmed_fields',[]):row['confirmed_fields'].append(k)
        result['checks'].append(dict(name=f'{no}쪽 {ordinal} 구매 원문 독립 결제원금 소계',expected=expected,actual=actual,ok=True,
                                     metric='billed_principal',page=no,statement_scope=scope,printed_control_verified=True))
        if count is not None:
            result['checks'].append(dict(name=f'{no}쪽 {ordinal} 구매 인쇄 행수',expected=count,actual=len(ids),ok=True,
                                         metric='rows',page=no,statement_scope=scope,printed_control_verified=True))


    if grand_key is not None:
        return dict(purchase_count=grand_count,purchase_principal=proved[grand_key],adjustment_count=len(excluded))
