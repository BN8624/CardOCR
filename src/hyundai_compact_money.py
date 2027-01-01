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

def row_window(y,neighbors,h):
    """A crop belongs to one row: use adjacent row midpoints, not a fixed
    height derived from one statement or a detector's padded bounding box."""
    centers=sorted(set(float(z) for z in neighbors if math.isfinite(float(z))))
    prev=max((z for z in centers if z<y-.002),default=None)
    nxt=min((z for z in centers if z>y+.002),default=None)
    before=y-prev if prev is not None else (nxt-y if nxt is not None else .014)
    after=nxt-y if nxt is not None else before
    if min(before,after)<.006:return None
    # Continue the adjacent spacing on page edges; huge blank spans are not
    # additional source content. Exclude the midpoint pixels from both rows.
    top=max(0,math.ceil((y-min(before/2,.014))*h))
    bottom=min(h,math.floor((y+min(after/2,.014))*h))
    return (top,bottom) if bottom-top>=6 else None


def _label_kind(label):
    if not _SUMMARY.fullmatch(label):return None
    if label.startswith(('청구할인','할인')):return 'adjustment'
    if label.startswith('총'):return 'grand'
    return 'purchase'


def _read_crops(images,reader):
    from ocr_worker import make_engine,recognize_crops
    if not images:return []
    if 'engine' not in reader:reader['engine']=make_engine(2)
    reads=[]
    for i in range(0,len(images),48):reads.extend(recognize_crops(reader['engine'],images[i:i+48]))
    return reads if len(reads)==len(images) else []


def _label_views(raw):
    """Two source views of one physical label line. Locate the text band
    using components, retain all original glyph pixels in that band. Only
    genuinely separate row rules / isolated peripheral specks are excluded."""
    import cv2,numpy as np
    if raw.size==0:return None
    h,w=raw.shape
    stats=cv2.connectedComponentsWithStats((raw<165).astype('uint8'),8)[2][1:]
    glyphs=[c for c in stats if c[3]>=3 and c[4]>=6 and not(c[2]>.60*w and c[3]<=3)]
    if not glyphs:return None
    left=min(int(c[0]) for c in glyphs);right=max(int(c[0]+c[2]) for c in glyphs)
    top=min(int(c[1]) for c in glyphs);bottom=max(int(c[1]+c[3]) for c in glyphs)
    if bottom-top<4 or bottom-top>h*.90:return None
    # No character-level modification. Both views retain the complete raw
    # text band across its original x span, even if a faint prefix was not
    # detected as a component. The second changes whitespace only.
    band=raw[max(0,top-4):min(h,bottom+4),:]
    if not band.size:return None
    padded=cv2.copyMakeBorder(band,4,4,4,4,cv2.BORDER_CONSTANT,value=255)
    # Trim only horizontal whitespace from the second view when it contains
    # no substantial source mark. First view keeps the entire label cell.
    yy,xx=np.where(band<205)
    if len(xx):
        a=max(0,int(xx.min())-3);c=min(w,int(xx.max()+1)+3)
        padded=cv2.copyMakeBorder(band[:,a:c],4,4,4,4,cv2.BORDER_CONSTANT,value=255)
    return [cv2.cvtColor(band,cv2.COLOR_GRAY2BGR),cv2.cvtColor(padded,cv2.COLOR_GRAY2BGR)]


def summary_labels(image,ts,cols,baseline,end,ys,reader):
    """Assemble printed summary rows structurally. A suffix token alone is
    not proof. Split or damaged labels require two exact source-crop reads;
    do not rewrite OCR mistakes into a preferred label."""
    h,w=image.shape;limit=cols['original_amount'][0]
    seeds=[t['y'] for t in ts if baseline+.008<t['y']<end+.01 and t['x']<limit
           and re.search(r'(?:소계|합계|총계)$',tight(t['t'])) and .70<=t['s']<=1]
    marks=cluster(seeds,.004);found={};jobs=[];pending=[]
    for y in marks:
        if any(abs(y-a)<_TOL for a in ys):continue
        row=sorted((t for t in ts if abs(t['y']-y)<_TOL and t['x']<limit),key=lambda z:z['x'])
        cnt=[i for i,t in enumerate(row) if re.search(r'\d{1,4}건',tight(t['t'])) or tight(t['t'])=='건']
        if len(cnt)!=1:continue
        ci=cnt[0];ct=row[ci]
        if tight(ct['t'])=='건':
            if ci<1 or not re.fullmatch(r'\d{1,4}',tight(row[ci-1]['t'])):continue
            ci-=1;ct=row[ci]
        label=row[:ci]
        if not label or any(_DATE.match(tight(t['t'])) for t in label):continue
        text=''.join(tight(t['t']) for t in label)
        typ=_label_kind(text)
        if len(label)==1 and typ is not None and .85<=label[0]['s']<=1 and label[0]['x0']<cols['date'][1]:
            found[y]=typ;continue
        # Candidate label fragments occupy source cells to the left of the
        # printed count. Full raw x span includes characters absent in OCR.
        # A separate adjacent date token anywhere in the row is a veto.
        if not all(.65<=t['s']<=1 for t in label):continue
        if not re.search(r'(?:소계|합계|총계)$',text):continue
        if any(t['x1']>ct['x0'] for t in label):continue
        L=max(0,round(cols['date'][0]*w));R=round((max(t['x1'] for t in label)+ct['x0'])/2*w)
        bounds=row_window(y,ys+marks,h)
        if bounds is None or not 0<=L<R<=w:continue
        T,B=bounds
        # Exclude only row separator space outside all label boxes and
        # within the midpoint window; whole visible source label remains.
        top=max(T,math.floor(min(t['y0'] for t in label)*h)-2)
        bottom=min(B,math.ceil(max(t['y1'] for t in label)*h)+2)
        if not top<bottom:continue
        views=_label_views(image[top:bottom,L:R])
        if views is None:continue
        jobs.extend(views);pending.append((y,typ))
    reads=_read_crops(jobs,reader)
    if len(reads)==2*len(pending):
        for (y,typ),(a,qa),(b,qb) in zip(pending,reads[::2],reads[1::2]):
            a,b=tight(a),tight(b);confirmed=_label_kind(a)
            if confirmed is not None and a==b and min(qa,qb)>=.85 and max(qa,qb)>=.90 and (typ is None or typ==confirmed):
                found[y]=confirmed
    return dict(sorted(found.items()))


def peripheral_blank(raw,text_height):
    """Outside a proven text-height band: only isolated, near-white
    sub-glyph-size scanner specks. Not valid inside the amount's text band.
    No dark stroke or connected digit-height fragment may be discarded."""
    import cv2,numpy as np
    if not raw.size:return True
    if (raw<205).any():return False
    stats=cv2.connectedComponentsWithStats((raw<245).astype('uint8'),8)[2][1:]
    height=max(2,round(text_height*.13));width=max(3,round(text_height*.27));area=max(4,round(text_height*.50))
    if any(c[2]>width or c[3]>height or c[4]>area for c in stats):return False
    # A vertical chain of disconnected specks cannot be made into several
    # harmless components merely by a faint gap between strokes.
    for c in stats:
        close=[d for d in stats if c[0]-2<=d[0]+d[2] and d[0]-2<=c[0]+c[2]
               and abs(c[1]-d[1])<=height+2]
        if close and max(d[1]+d[3] for d in close)-min(d[1] for d in close)>max(height,round(text_height*.22)):return False
    return True


def physical_blank(image,col,y,neighbors,date_col=None):
    import numpy as np
    h,w=image.shape;bounds=row_window(y,neighbors,h)
    if bounds is None:return False
    lo,hi=col;top,bottom=bounds;x=image[top:bottom,round(lo*w):round(hi*w)]
    if date_col is None:return micro_blank(x)
    # A date and amount on the same physical line have a shared text-height
    # band. The centre uses the unchanged strict blank test. Only separated
    # outer light specks that are much smaller than any source glyph qualify.
    dl,dr=date_col;ink=image[top:bottom,round(dl*w):round(dr*w)]<165
    yy=np.flatnonzero(ink.sum(1)>=2) if ink.size else []
    if not len(yy):return False
    height=int(yy[-1]-yy[0]+1);margin=max(1,round(height*.045))
    a,b=max(0,int(yy[0])-margin),min(x.shape[0],int(yy[-1])+1+margin)
    return (micro_blank(x[a:b]) and peripheral_blank(x[:a],height) and peripheral_blank(x[b:],height))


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

def _adjustment_suffix(row,y,image,cols,neighbors,reader):
    """The OCR may omit the Latin M preceding a printed Korean suffix.
    Reread the source suffix at whitespace boundaries; never add M solely
    because an unpriced transaction or the arithmetic count is inconvenient."""
    import cv2,numpy as np
    label=tight(row.get('merchant') or '')
    if label.endswith('M포인트사용'):return True
    if not label.endswith('포인트사용'):return False
    h,w=image.shape;bounds=row_window(y,neighbors,h)
    if bounds is None:return False
    T,B=bounds;lo,hi=cols['merchant'];L,R=round(lo*w),round(hi*w)
    views=_label_views(image[T:B,L:R])
    if views is None:return False
    band=cv2.cvtColor(views[0],cv2.COLOR_BGR2GRAY)
    yy,xx=np.where(band<165)
    if not len(xx):return False
    height=int(yy.max()-yy.min()+1);right=int(xx.max()+1)
    # Candidate cuts must be between real glyphs, never inside a stroke.
    # Six printed characters occupy a range of glyph-height multiples;
    # variable merchant prefix length and arbitrary x positions are allowed.
    empty=(band<205).sum(0)==0
    spans=np.flatnonzero(np.diff(np.r_[False,empty,False])).reshape(-1,2)
    cuts=[int((a+b)//2) for a,b in spans if b-a>=2 and 3.2*height<=right-(a+b)/2<=7.2*height]
    cuts=sorted(set(cuts),key=lambda x:abs(right-x-4.7*height))[:8]
    jobs=list(views);pairs=[]
    for x in cuts:
        suffix=band[:,x:min(band.shape[1],right+3)]
        if suffix.size==0:continue
        pair=[]
        for pad in (2,7):
            pair.append(cv2.cvtColor(cv2.copyMakeBorder(suffix,pad,pad,pad,pad,cv2.BORDER_CONSTANT,value=255),cv2.COLOR_GRAY2BGR))
        pairs.append((len(jobs),len(jobs)+1));jobs.extend(pair)
    reads=_read_crops(jobs,reader)
    if len(reads)!=len(jobs):return False
    if not any(tight(v).endswith('M포인트사용') and .60<=q<=1 for v,q in reads[:2]):return False
    isolated=[j for pair in pairs for j in pair if tight(reads[j][0])=='M포인트사용' and .85<=reads[j][1]<=1]
    # One exact isolated suffix and a separate high-confidence source view
    # containing the same suffix; primary OCR already retained 포인트사용.
    # The arbitrary left-cut candidates which clip prefix text cannot veto
    # a true suffix, and a bare full-row guess cannot authorize exclusion.
    if any(any(k!=j and tight(v).endswith('M포인트사용') and .90<=q<=1
               for k,(v,q) in enumerate(reads)) for j in isolated):return True
    # A whole-source high-confidence M-point label and a separate source
    # read of the exact Korean point-use phrase suffice to identify the
    # discount adjustment (not to correct the merchant's printed text).
    # The dedicated discount subtotal and confirmed blank money cells are
    # still mandatory; no missing original amount becomes a discount.
    return any(any(k!=j and tight(v).endswith('포인트사용') and .90<=q<=1
                   for k,(v,q) in enumerate(reads))
               for j,(v,q) in enumerate(reads[:2]) if tight(v).endswith('M포인트사용') and .90<=q<=1)


def adjustment_candidate(row,positions,y,image,cols,source_cols,neighbors,reader):
    # Only explicitly printed non-money M-point adjustment; the amount
    # cells must be genuinely blank across the entire header guard lane.
    if not all(row.get(k) is None and matching(positions[k],y) is None
               and physical_blank(image,source_cols[k],y,neighbors,cols['date']) for k in _FIELDS):return False
    if matching(positions['merchant'],y) is None:return False
    return _adjustment_suffix(row,y,image,cols,neighbors,reader)


def matching(positions,y,tol=_TOL):
    found=[x for x in positions if abs(x-y)<=tol]
    return found[0] if len(found)==1 else None

def exact_inventory(positions,ys):
    if len(positions)!=len(ys):return False
    got=[matching(positions,y) for y in ys]
    return None not in got and len(set(got))==len(ys) and got==sorted(got)

def _peripheral_region(image,top,bottom,L,R,text_height):
    """Outside a proven glyph band, recognize a separate physical table
    separator as a connected long thin source component. A tilted rule is
    not required to occupy every x at a single pixel y. No pixel in the
    actual glyph crop is erased or replaced."""
    import cv2,numpy as np
    if top>=bottom:return True
    raw=image[top:bottom,L:R]
    if peripheral_blank(raw,text_height):return True
    h,w=image.shape;pad=max(6,round(text_height*.65));t=max(0,top-pad);b=min(h,bottom+pad)
    source=image[t:b,:]
    # Evaluate original dark and near-white support. Geometry-only closing
    # bridges one-pixel scan gaps of a long rule; a digit or a minus in one
    # column cannot extend through independently located neighboring columns.
    rule=np.zeros(source.shape,dtype=bool)
    for th in (205,235,245):
        mask=(source<th).astype('uint8')
        joined=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((1,3),np.uint8))
        n,labels,stats,_=cv2.connectedComponentsWithStats(joined,8)
        for k in range(1,n):
            x,y,ww,hh,area=(int(v) for v in stats[k])
            if not(ww>=w*.62 and hh<=max(3,round(text_height*.38)) and area>=w*.24):continue
            if x>=L-w*.03 or x+ww<=R+w*.03:continue
            rule|=(labels==k)
        # A skewed scanned rule can be fragmented by JPEG noise. Prove its
        # continuous long slanted path in the source beyond both sides of
        # this cell. A Hough line supplies geometry only; actual text pixels
        # remain untouched in the original crop.
        lines=cv2.HoughLinesP(mask,1,np.pi/1800,max(40,round(w*.06)),
                              minLineLength=round(w*.55),maxLineGap=round(w*.025))
        if lines is not None:
            for x1,y1,x2,y2 in np.asarray(lines).reshape(-1,4):
                x1,y1,x2,y2=map(int,(x1,y1,x2,y2))
                if x2<x1:x1,y1,x2,y2=x2,y2,x1,y1
                if x2-x1<w*.55 or x1>=L-w*.02 or x2<=R+w*.02:continue
                if abs(y2-y1)>.025*(x2-x1):continue
                xs=np.arange(x1,x2+1);ys=np.rint(y1+(y2-y1)*(xs-x1)/(x2-x1)).astype(int)
                radius=max(2,round(text_height*.13));support=np.zeros(len(xs),dtype=bool)
                for off in range(-radius,radius+1):
                    q=ys+off;inside=(q>=0)&(q<source.shape[0]);support[inside]|=mask[q[inside],xs[inside]].astype(bool)
                if support.mean()<.68:continue
                for off in range(-radius,radius+1):
                    q=ys+off;inside=(q>=0)&(q<source.shape[0]);rule[q[inside],xs[inside]]=True
    hit=rule[top-t:bottom-t,L:R]
    if not hit.any():return False
    # Only pixels on an independently located rule component are omitted
    # from this OUTER-SPACE check; actual source text crop never sees an
    # altered raster. Any other connected stroke must still be proven speck.
    remainder=raw.copy();remainder[hit]=255
    return peripheral_blank(remainder,text_height)


def _pale_outer_rule(image,top,bottom,L,R,text_top,text_bottom,text_height):
    """Prove a detached, sparse pale separator independently of the cell.

    Only outer space around an already located text band may use this witness.
    Fit exclusively on both sides of the cell, require a unique narrow peak
    and dispersed sub-glyph fragments in the cell, and keep every glyph pixel
    intact. Dark ink, sign/digit-height marks, isolated dashes and unbound
    fragments are not treated as a rule.
    """
    import cv2,numpy as np
    h,w=image.shape
    raw=image[top:bottom,L:R]
    if not raw.size or text_height<12 or (raw<205).any():return False
    yy,xx=np.where(raw<245)
    if not len(xx) or xx.max()-xx.min()<(R-L)*.70:return False
    stats=cv2.connectedComponentsWithStats((raw<245).astype('uint8'),8)[2][1:]
    if len(stats)<10:return False
    if any(a[2]>max(3,round(text_height*.35)) or a[3]>max(2,round(text_height*.10))
           or a[4]>max(4,round(text_height*.55)) for a in stats):return False
    edges=np.linspace(0,R-L,7,dtype=int)
    if sum(bool((raw[:,a:b]<245).any()) for a,b in zip(edges,edges[1:]))<5:return False

    # Search a bounded family in the original image. Keep the target lane
    # out of the objective, including its immediate neighbors at the edges.
    xs=np.arange(round(w*.055),round(w*.945),max(1,round(w/1240)))
    mid=(L+R)/2;frac=(xs-mid)/w
    left=xs<L-w*.02;right=xs>R+w*.02;outside=left|right
    edges=np.linspace(xs[0],xs[-1]+1,13)
    masks=[outside&(xs>=a)&(xs<b) for a,b in zip(edges,edges[1:])]
    masks=[m for m in masks if m.sum()>=20]
    if len(masks)<6 or min(left.sum(),right.sum())<40:return False
    radius=max(1,round(text_height*.035))
    tolerance=max(1.5,text_height*.085)
    shift=max(4,round(text_height*.13));far=max(6,round(text_height*.20))
    offsets=np.arange(-radius,radius+1)[:,None]
    best=None;alternatives=[]
    for rise in np.arange(-w*.02,w*.02+1,max(1,round(text_height*.03))):
        for y in np.arange(top+1,bottom-1,.5):
            line=np.rint(y+rise*frac).astype(int)
            if line.min()<far+radius or line.max()>=h-far-radius:continue
            hits=np.any(image[line[None,:]+offsets,xs[None,:]]<245,axis=0)
            rates=[hits[m].mean() for m in masks]
            key=(sum(v>=.03 for v in rates),min(hits[left].mean(),hits[right].mean()),np.mean(rates))
            if best is None or key>best[0]:best=(key,y,rise,line,hits)
            p=hits[outside].mean()
            if key[0]>=max(6,len(masks)-1) and key[1]>=.08 and p>=.12:
                alternatives.append((y,rise,p))
    if best is None:return False
    (spread,both,_),y,rise,line,hits=best
    peak=hits[outside].mean()
    if spread<max(6,len(masks)-1) or both<.08 or peak<.12:return False
    # A similarly supported different source line within the search window
    # makes ownership ambiguous, even if the off-peak parallel samples are
    # empty. Compare the independent fits at both boundaries of this cell.
    for ay,ar,ap in alternatives:
        if ap<.85*peak:continue
        if max(abs(ay-y+(ar-rise)*(x-mid)/w) for x in (L,R))>tolerance:return False
    adjacent=max(np.any(image[line[None,:]+d+offsets,xs[None,:]]<245,axis=0)[outside].mean()
                 for d in (-far,-shift,shift,far))
    if peak<=3*adjacent:return False
    yl=y+rise*(L-mid)/w;yr=y+rise*(R-mid)/w
    stripe_top=min(yl,yr)-tolerance;stripe_bottom=max(yl,yr)+tolerance
    # Entire separator must lie in detached outer space, far from actual
    # text strokes even allowing the fit tolerance. Never mask sign ink.
    separation=max(2,round(text_height*.10))
    if not(stripe_bottom<=text_top-separation or stripe_top>=text_bottom+separation):return False
    expected=y+rise*(xx+L-mid)/w
    if np.any(np.abs(yy+top-expected)>tolerance):return False
    return True


def _amount_band(image,T,B,L,R,x0,x1,y,diagnostic=None):
    """Unique raw digit-height text band anchored by the source row.
    Use a projection for band location only; all pixels in that band remain
    intact. A distinct horizontal line cannot become part of a digit."""
    import cv2,numpy as np
    h,w=image.shape;raw=image[T:B,x0:x1];z=(raw<205).astype('uint8')
    if not z.size or z.shape[1]<3:return None
    # Retain even the small ascender/descender at the very top of a glyph.
    # Physically distant row rules form a separate thin projection span;
    # unlike morphology on each digit, this never eats its horizontal stroke.
    active=(z.sum(1)>=1).astype('uint8')[:,None]
    active=cv2.morphologyEx(active,cv2.MORPH_CLOSE,np.ones((max(2,round(h*.0006)),1),np.uint8)).ravel()
    spans=np.flatnonzero(np.diff(np.r_[0,active,0])).reshape(-1,2)
    bands=[(int(a)+T,int(b)+T) for a,b in spans if max(4,h*.0025)<=b-a<=h*.018]
    if len(bands)!=1:
        if len(bands)>1 and diagnostic is not None:diagnostic['status']='source_conflict'
        return None
    a,b=bands[0];height=b-a
    if abs((a+b)/(2*h)-y)>_TOL:return None
    margin=max(3,round(height*.12));at=max(T,a-margin);ab=min(B,b+margin)
    if at>=ab:return None
    for lo,hi in ((T,at),(ab,B)):
        if _peripheral_region(image,lo,hi,L,R,height):continue
        if _pale_outer_rule(image,lo,hi,L,R,a,b,height):continue
        if diagnostic is not None and hi>lo:
            # A detached digit-height source component outside the proven
            # glyph band is contradictory geometry, not an ordinary unclear
            # row-rule fringe. Do not preserve an incomplete amount scope
            # by silently treating that other ink as whitespace.
            z=image[lo:hi,L:R];parts=cv2.connectedComponentsWithStats((z<235).astype('uint8'),8)[2][1:]
            if any(p[2]>=2 and p[3]>=max(4,round(height*.40)) for p in parts):diagnostic['status']='source_conflict'
        return None
    return at,ab,height


def _grand_faint_uncertainty(raw,ax,bx,yt,yb,text_height):
    """Classify only an inconclusive grand-control margin, not a number.
    Compact near-white specks entirely above/below the digit/possible sign
    centre do not constitute a contradictory printed digit. Keep the grand
    amount UNVERIFIED; this witness can preserve an independently complete
    purchase subtotal scope, never approve the grand value itself."""
    import cv2,numpy as np
    if yb<=yt or text_height<4:return False
    centre_lo=yt+(yb-yt)*.34;centre_hi=yt+(yb-yt)*.66
    max_dim=max(2,round(text_height*.15));max_area=max(4,round(text_height**2*.018))
    uncertain=False
    for z in (raw[:,:ax],raw[:,bx:]):
        if not z.size or micro_blank(z):continue
        uncertain=True
        if (z<228).any():return False
        stats=cv2.connectedComponentsWithStats((z<245).astype('uint8'),8)[2][1:]
        if not len(stats):return False
        for x,y,w,h,a in stats:
            if w>max_dim or h>max_dim or a>max_area:return False
            if not(y+h<=centre_lo or y>=centre_hi):return False
        # A cloud of faint fragments can still be a digit-height stroke.
        # A separate upper/lower fringe may occupy only a sub-glyph band.
        for side in (0,1):
            g=[q for q in stats if (q[1]+q[3]<=centre_lo)==(side==0)]
            if g and max(q[1]+q[3] for q in g)-min(q[1] for q in g)>max(3,round(text_height*.30)):return False
    return uncertain


def crop_box(image,tokens,y,col,neighbors,*,diagnostic=None,grand_diagnostic=None):
    """Cell ROI with complete raw ink ownership by one primary OCR token.
    No stroke, separator, punctuation or sign is erased to force agreement.
    """
    import cv2,numpy as np
    h,w=image.shape
    bounds=row_window(y,neighbors,h)
    if bounds is None:return None
    T,B=bounds;lo,hi=col;L,R=round(lo*w),round(hi*w)
    if not(0<=L<R<=w and 0<=T<B<=h):return None
    owners=[v for v in tokens if lo<=v['x']<hi and T<=v['y']*h<B]
    if len(owners)!=1:return None
    owner=owners[0];rawtext=owner['t'];v=signed(rawtext)
    if v is None or not(.80<=owner['s']<=1):return None
    a,b,c,d=(owner['x0']*w,owner['y0']*h,owner['x1']*w,owner['y1']*h)
    if not(L<=a<c<=R and b<d and T<d and b<B):return None
    x0,x1=max(L,math.floor(a)),min(R,math.ceil(c))
    band=_amount_band(image,T,B,L,R,x0,x1,y,diagnostic)
    if band is None:return None
    at,ab,hh=band
    # A detector can pad into empty row-dividing space, but a glyph cannot
    # cross the physical midpoint. Any excluded source pixels must prove
    # specks or a separately identified table rule.
    if b<T and not _peripheral_region(image,max(0,math.floor(b)),T,x0,x1,hh):return None
    if d>B and not _peripheral_region(image,B,min(h,math.ceil(d)),x0,x1,hh):return None
    margin=max(2,round(min(w,h)*.0015))
    # Overlap with another source token inside the active text band is
    # still ambiguous. Its padded whitespace outside the band is not ink.
    for t in tokens:
        if t is owner:continue
        x0,x1=round(t['x0']*w),round(t['x1']*w);y0,y1=round(t['y0']*h),round(t['y1']*h)
        il,ir,it,ib=max(L,x0),min(R,x1),max(at,y0),min(ab,y1)
        if il<ir and it<ib and (image[it:ib,il:ir]<235).any():
            if diagnostic is not None:diagnostic['status']='source_conflict'
            return None
    # Preserve the whole original header cell horizontally; inspect the
    # row-exterior vertical space separately instead of treating scan dots
    # at a midpoint as part of a digit. Never trim actual number-height ink.
    raw=image[at:ab,L:R].copy()
    yy,xx=np.where(raw<205)
    if not len(xx):return None
    xl,xr,yt,yb=int(xx.min()),int(xx.max()+1),int(yy.min()),int(yy.max()+1)
    if min(xl,R-L-xr)<2 or min(yt,ab-at-yb)<1:return None
    if xl+L<a-margin or xr+L>c+margin or yt+at<b-margin or yb+at>d+margin:
        # Strong original ink beyond the sole token envelope cannot become
        # an ignored alternative digit/sign for a partially saved scope.
        if diagnostic is not None:diagnostic['status']='source_conflict'
        return None
    ax,bx=max(0,math.floor(a-L-margin)),min(raw.shape[1],math.ceil(c-L+margin))
    if any(not micro_blank(q) for q in (raw[:,:ax],raw[:,bx:]) if q.size):
        if grand_diagnostic is not None and _grand_faint_uncertainty(raw,ax,bx,yt,yb,hh):
            # No numeric value is approved from this crop. Record only the
            # absence of contradictory digit/sign-height geometry so an
            # independently verified purchase subtotal may be retained.
            grand_diagnostic['status']='faint_margin_inconclusive'
        elif diagnostic is not None:
            # A substantial outer stroke or possible digit-height/faint
            # sign is contradictory source geometry, unlike tiny scanner
            # specks. The affected cell still remains unconfirmed either way.
            for z in (raw[:,:ax],raw[:,bx:]):
                if z.size and (z<205).any():diagnostic['status']='source_conflict'
                if z.size:
                    parts=cv2.connectedComponentsWithStats((z<245).astype('uint8'),8)[2][1:]
                    if any(p[2]>max(3,round(hh*.28)) or p[3]>max(3,round(hh*.28)) for p in parts):diagnostic['status']='source_conflict'
        return None
    # Keep all faint marks in the active cell. A leading minus or omitted
    # digit in whole header lane must remain visible or veto the crop.
    yy,xx=np.where(raw<245)
    if not len(xx):return None
    pad=max(2,round(h*.0007))
    cropped=raw[max(0,int(yy.min())-pad):min(raw.shape[0],int(yy.max()+1)+pad),
                max(0,int(xx.min())-pad):min(raw.shape[1],int(xx.max()+1)+pad)].copy()
    if np.count_nonzero(cropped<245)!=len(xx) or not sign_proof(cropped,v[1]):
        if diagnostic is not None:diagnostic['status']='source_conflict'
        return None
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

def read_proofs(image,ts,requests,neighbors,reader=None,audit=None):
    """Direct independent cell OCR. A lower-confidence primary or an
    inconclusive crop read needs corroboration from two original-pixel
    views. A confident contradictory numeric reading is never voted away."""
    import cv2,math
    jobs=[];keys=[];h=image.shape[0];audit={} if audit is None else audit
    for key,y,lane in requests:
        gd={} if key[0]=='grand' else None;diag={}
        proof=crop_box(image,ts,y,lane,neighbors,diagnostic=diag,grand_diagnostic=gd)
        if proof is None:
            if gd and gd.get('status'):audit[key]=gd['status']
            if diag.get('status'):audit[key]=diag['status']
            continue
        val,im=proof;bounds=row_window(y,neighbors,h)
        if bounds is None:continue
        T,B=bounds;owners=[v for v in ts if lane[0]<=v['x']<lane[1] and T<=v['y']*h<B]
        if len(owners)!=1:continue
        jobs.append(im);keys.append((key,val,owners[0]['s']))
    if not jobs:return {}
    reader={} if reader is None else reader
    reads=_read_crops(jobs,reader)
    if len(reads)!=len(keys):return {}
    accepted={};pending=[];extra=[]
    def high(s,q):return type(q) in (int,float) and math.isfinite(q) and .90<=q<=1 and signed(s) is not None
    for i,((key,val,quality),(s,q)) in enumerate(zip(keys,reads)):
        got=signed(s);good=high(s,q) and got==val
        if high(s,q) and got!=val:audit[key]='conflict';continue
        if good and quality>=.85:accepted[key]=val[0];audit[key]='verified';continue
        # Same complete original cell, only whitespace and scale differ.
        # No threshold or stroke shape is edited, no value inferred from a
        # subtotal. The raw first view must not contradict the source.
        im=jobs[i];pad=cv2.copyMakeBorder(im,5,5,9,9,cv2.BORDER_CONSTANT,value=(255,255,255))
        scaled=cv2.resize(im,None,fx=2,fy=2,interpolation=cv2.INTER_CUBIC)
        extra.extend([pad,scaled]);pending.append((key,val,good));audit[key]='crop_reread_inconclusive'
    again=_read_crops(extra,reader)
    if len(again)==len(extra):
        for (key,val,good),r1,r2 in zip(pending,again[::2],again[1::2]):
            if any(high(s,q) and signed(s)!=val for s,q in (r1,r2)):audit[key]='conflict';continue
            n=int(good)+sum(high(s,q) and signed(s)==val for s,q in (r1,r2))
            if n>=2:accepted[key]=val[0];audit[key]='verified'
    return accepted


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

def _primary_printed_control(ts,y,col,neighbors,h):
    """Unique high-quality primary printed control candidate. Used solely
    to detect contradictions; never a independently confirmed total."""
    bounds=row_window(y,neighbors,h)
    if bounds is None:return None
    T,B=bounds;lo,hi=col
    owners=[t for t in ts if lo<=t['x']<hi and T<=t['y']*h<B]
    if len(owners)!=1:return None
    q=owners[0]
    if not(.90<=q['s']<=1 and lo<=q['x0']<q['x1']<=hi):return None
    v=signed(q['t'])
    return v[0] if v is not None else None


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
    reader={} if reader is None else reader
    kinds=summary_labels(image,ts,cols,baseline,end,ys,reader)
    marks=list(kinds)
    if not marks:return
    cols=lanes(g,ts,ys+marks)
    if cols is None:return
    source_cols=source_cell_lanes(header_cols,cols)
    # More than one physical field claiming the same pixels is ambiguous.
    if source_cols['original_amount'][1]>source_cols['billed_principal'][0]:return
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
        if not ids or kinds.get(mark) not in ('purchase','grand'):continue
        nonp=[i for i in ids if adjustment_candidate(page_rows[i],positions,ys[i],image,cols,source_cols,neighbors,reader)]
        if nonp:
            # Adjustment rows may be printed *inside* the purchase table.
            # Exclusion requires a separate explicit discount subtotal with
            # matching printed count, not a blank amount alone.
            next_marks=marks[ordinal:]
            adjustment_marks=[]
            for upcoming in next_marks:
                kind=kinds.get(upcoming)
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
        grands=[m for m in marks if kinds.get(m)=='grand' and m>max(ys)]
        if len(grands)!=1 or sorted(all_purchase+excluded)!=list(range(len(page_rows))):return
        grand=grands[0];grand_count,ok=_count(ts,grand,cols)
        if not ok or grand_count!=len(all_purchase):return
        grand_key=('grand',no);requests.append((grand_key,grand,source_cols['billed_principal']))
    audit={};proved=read_proofs(image,ts,requests,neighbors,reader,audit)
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
    grand_verified=False;partial_direct=False
    if grand_key is not None:
        if len(accepted)==len(groups):
            total=sum(accepted_amounts)
            if grand_key in proved:
                if total!=proved[grand_key]:return
                grand_verified=True
            else:
                if audit.get(grand_key) not in ('faint_margin_inconclusive','crop_reread_inconclusive'):return
                primary=_primary_printed_control(ts,grand,source_cols['billed_principal'],neighbors,image.shape[0])
                if primary is None or primary!=total:return
        else:
            # Explicit separate purchase/adjustment/grand partition is fully
            # physically identified above. When individual cells are source-
            # proven but the printed subtotal is not independently complete,
            # keep ONLY those direct cells in REVIEW, not a successful amount
            # scope. A primary printed subtotal/grand may veto, never certify.
            # Any explicit numeric/sign/source conflict on a principal or
            # printed control rejects this partial preservation wholesale.
            if sorted(all_purchase+excluded)!=list(range(len(page_rows))):return
            if audit.get(grand_key) in ('conflict','source_conflict'):return
            primary_total=0
            for ordinal,ids,key,count,nonp in groups:
                if audit.get(key) in ('conflict','source_conflict'):return
                if any(audit.get((i,'billed_principal')) in ('conflict','source_conflict') for i in ids):return
                values=[page_rows[i].get('billed_principal') for i in ids]
                if any(type(v) is not int for v in values):return
                subtotal=sum(values)
                printed=_primary_printed_control(ts,marks[ordinal-1],source_cols['billed_principal'],neighbors,image.shape[0])
                if printed is None or printed!=subtotal or key in proved and proved[key]!=subtotal:return
                primary_total+=subtotal
            primary_grand=_primary_printed_control(ts,grand,source_cols['billed_principal'],neighbors,image.shape[0])
            if primary_grand is None or primary_grand!=primary_total or grand_key in proved and proved[grand_key]!=primary_total:return
            # Valid independent direct cells remain useful even while their
            # aggregate scope is unverified. No scope ID or passed monetary
            # check is manufactured for an incomplete group.
            completed={ordinal for ordinal,_,_,_ in accepted}
            for ordinal,ids,key,count,nonp in groups:
                if ordinal in completed:continue
                for i in ids:
                    row=page_rows[i]
                    for k in _FIELDS:
                        if (i,k) in proved and row.get(k)==proved[i,k] and row.get('field_issues',{}).get(k)==[_DIAGNOSTIC]:
                            row['field_issues'].pop(k,None)
                            if k not in row.setdefault('confirmed_fields',[]):row['confirmed_fields'].append(k)
                result['checks'].append(dict(name=f'{no}쪽 {ordinal} 구매 원금 소계 독립 검산 미완료',
                                             expected=None,actual=None,ok=False,printed_control_verified=False))
            result.setdefault('errors',[]).append(f'{no}쪽 구매 소계 원금 검산 미완료 — 독립 판독 셀만 검토용 보존')
            partial_direct=True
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
        return dict(purchase_count=grand_count,purchase_principal=None if partial_direct else sum(accepted_amounts),adjustment_count=len(excluded),grand_amount_verified=grand_verified,partial_direct=partial_direct)
