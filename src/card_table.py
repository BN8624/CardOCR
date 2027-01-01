"""Geometry + fail-closed primitives used by Shinhan and KB statement layouts."""
import re, unicodedata
from datetime import date
from statistics import median

def clean(v):
    return unicodedata.normalize('NFKC',str(v)).strip()

def tight(v):
    return re.sub(r'\s+', '',clean(v))

def amount(s,allow_currency=False):
    # Do not concatenate adjacent OCR numeric boxes into a new amount.
    if re.search(r'\d\s+\d',clean(s)):return None
    s=tight(s).replace('−','-').replace('–','-')
    # Explicit KRW markers in a won-only column are notation, not digits.
    # Accept one marker at an edge only; never join separated numeric boxes.
    won=chr(0x20a9)
    suffix=chr(0xc6d0)
    if won in s or suffix in s:
        if not allow_currency:return None
        if s.count(won)+s.count(suffix)!=1:return None
        if s.startswith(won):s=s[1:]
        elif len(s)>1 and s[0] in '+-' and s[1]==won:s=s[0]+s[2:]
        elif s.endswith(suffix):s=s[:-1]
        else:return None
    # In a won-only integer column the period is also used/read as a thousands separator.
    # With two fractional digits this rule cannot fire (foreign money remains distinct).
    if re.fullmatch(r'[-+]?\d{1,3}(?:[.]\d{3})+',s):s=s.replace('.',',')
    if not re.fullmatch(r'[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)',s):return None
    return int(s.replace(',',''))

def won_amount(s):
    return amount(s,allow_currency=True)

def iso(y,m,d):
    try:return date(int(y),int(m),int(d)).isoformat()
    except (TypeError,ValueError):return None

def dates(s):
    return re.findall(r'(?<!\d)(20\d{2})[.년/\- ]+(\d{1,2})[.월/\- ]+(\d{1,2})(?!\d)',clean(s))

def start(issuer,layout):
    return dict(issuer=issuer,layout=layout,rows=[],checks=[],warnings=[],errors=[],covered_pages=[],excluded_pages=[])

def error(r,msg):
    if msg not in r['errors']:r['errors'].append(msg)

def check(r,n,e,a,metric=None,page=None):
    if e is None:
        error(r,n+' 인쇄값 미확인');return
    item=dict(name=n,expected=e,actual=a,ok=e==a)
    if metric:item['metric']=metric
    if page is not None:item['page']=page
    r['checks'].append(item)
    if e!=a:error(r,n+' 불일치')

def page_tokens(p):
    w,h=p['width'],p['height']
    return [dict(t=clean(z['text']),s=float(z.get('score',0)),x=(z['box'][0]+z['box'][2])/2/w,y=(z['box'][1]+z['box'][3])/2/h,
                 x0=z['box'][0]/w,x1=z['box'][2]/w,y0=z['box'][1]/h,y1=z['box'][3]/h,
                 source_box_on_canvas=(0<=z['box'][0]<=z['box'][2]<=w and 0<=z['box'][1]<=z['box'][3]<=h))
            for z in p['tokens']]

def tjoin(ts):
    return ' '.join(z['t'] for z in sorted(ts,key=lambda z:(round(z['y']/.011),z['x'])))

def nearby(ts,y,dy):
    return sorted((z for z in ts if abs(z['y']-y)<dy), key=lambda z:z['x'])

def token_on_canvas(z):
    # A source box outside the original image remains incomplete even
    # when rotation happens to move its bounding rectangle into view.
    return (z.get('source_box_on_canvas',True) and
            0<=z['x0']<=z['x1']<=1 and 0<=z['y0']<=z['y1']<=1)


def clipped_token_overlap(ts,y,lo,hi,dy):
    return any(not token_on_canvas(z) and z['x0']<hi and z['x1']>lo
               and z['y0']<y+dy and z['y1']>y-dy for z in ts)


def source_val(ts,y,lo,hi,dy):
    zs=[z for z in nearby(ts,y,dy) if token_on_canvas(z) and lo<=z['x']<hi and z['x0']>=lo-.008 and z['x1']<=hi+.008]
    return ' '.join(z['t'] for z in zs), (min(z['s'] for z in zs) if zs else 0.)

def cluster(v,tol):
    g=[]
    for x in sorted(v):
        if g and x-g[-1][0]<tol:g[-1].append(x)
        else:g.append([x])
    return [median(a) for a in g]

_ocr=None
class Table:
    def __init__(self,p):
        self.ts=page_tokens(p);self.img=None;self.cv=None;self.deskew_angle=0.
        if p.get('image_path'):
            import cv2 as cv,numpy as np
            # imdecode for Windows non-ASCII paths.
            self.img=cv.imdecode(np.fromfile(p['image_path'],dtype=np.uint8),cv.IMREAD_GRAYSCALE)
            if self.img is None:raise ValueError('원본 쪽 이미지를 열 수 없습니다.')
            self.cv=cv;self.np=np;self.h,self.w=self.img.shape
            # Deskew with page-wide rules, never rotate by a large guessed angle.
            small=cv.resize(self.img,(900,round(self.h*900/self.w)))
            lines=cv.HoughLinesP(cv.Canny(small,65,130),1,np.pi/1440,100,minLineLength=260,maxLineGap=15)
            slopes=[] if lines is None else [np.rad2deg(np.arctan2(y2-y1,x2-x1)) for x1,y1,x2,y2 in lines.reshape(-1,4) if x2>x1 and abs(y2-y1)<(x2-x1)*.021]
            theta=float(median(slopes)) if len(slopes)>2 else 0.
            if abs(theta)>.024:
                self.deskew_angle=theta
                mat=cv.getRotationMatrix2D((self.w/2,self.h/2),theta,1.)
                self.img=cv.warpAffine(self.img,mat,(self.w,self.h),flags=cv.INTER_LINEAR,borderValue=255)
                self._deskew_inverse=cv.invertAffineTransform(mat)
                for z in self.ts:
                    # Keep the full-page OCR box in the same coordinate
                    # system as its rotated center and all crop apertures.
                    # Transform all corners of the original axis-aligned
                    # box; the enclosing bounds are conservative at edges.
                    corners=np.array([[x*self.w,y*self.h,1] for x in (z['x0'],z['x1'])
                                      for y in (z['y0'],z['y1'])])
                    rotated=corners @ mat.T
                    z['x0'],z['x1']=rotated[:,0].min()/self.w,rotated[:,0].max()/self.w
                    z['y0'],z['y1']=rotated[:,1].min()/self.h,rotated[:,1].max()/self.h
                    z['x'],z['y']=(z['x0']+z['x1'])/2,(z['y0']+z['y1'])/2
            _,self.ink=cv.threshold(self.img,0,255,cv.THRESH_BINARY_INV|cv.THRESH_OTSU)
    def centers(self,lo,hi,top,bottom,dy):
        if self.img is None:
            return cluster([z['y'] for z in self.ts if lo<z['x']<hi and top<z['y']<bottom],dy*1.2)
        cv,np,w,h=self.cv,self.np,self.w,self.h
        x=self.ink[int(top*h):int(bottom*h),int(lo*w):int(hi*w)]
        if x.size==0:return []
        x=cv.subtract(x,cv.morphologyEx(x,cv.MORPH_OPEN,np.ones((1,max(8,int(x.shape[1]*.60))),np.uint8)))
        proj=np.count_nonzero(x,axis=1)>max(2,int(x.shape[1]*.034))
        proj=cv.morphologyEx(proj.astype('uint8')[:,None],cv.MORPH_CLOSE,np.ones((max(2,round(h*.0009)),1),np.uint8)).ravel()
        diff=np.diff(np.r_[0,proj,0].astype(int)); a=np.where(diff==1)[0];b=np.where(diff==-1)[0]
        return [(u+v)/2/h+int(top*h)/h for u,v in zip(a,b) if h*.0028<v-u<h*.018]
    def cells(self,ys,cols,dy):
        out=[]; rec=[];idx=[]
        for i,y in enumerate(ys):
            row={}
            for key,(lo,hi) in cols.items():
                src,score=source_val(self.ts,y,lo,hi,dy)
                row[key]=[src,score,'',-1. if self.img is not None else 0.]
                if self.img is None:continue
                cv,np,h,w=self.cv,self.np,self.h,self.w
                # A clipped crop or deskew-generated border is not a
                # complete reread. Do not hide clipped source token ink.
                if not (0<=y-dy<y+dy<=1 and 0<=lo<hi<=1):continue
                if clipped_token_overlap(self.ts,y,lo,hi,dy):continue
                if self.deskew_angle:
                    corners=np.array([[x*w,v*h,1] for x in (lo,hi) for v in (y-dy,y+dy)])
                    raw=corners@self._deskew_inverse.T
                    if (raw[:,0].min()<0 or raw[:,0].max()>w or
                        raw[:,1].min()<0 or raw[:,1].max()>h):continue
                a,b,c,d=int((y-dy)*h),int((y+dy)*h),int(lo*w),int(hi*w)
                im=self.img[a:b,c:d];ink=self.ink[a:b,c:d].copy()
                if not ink.size:continue
                # Remove horizontal grid/separator lines, including short dotted fragments at margins.
                grid=cv.morphologyEx(ink,cv.MORPH_OPEN,np.ones((1,max(13,int(ink.shape[1]*.63))),np.uint8))
                ink=cv.subtract(ink,grid)
                line=np.count_nonzero(ink,axis=1)
                lim=max(1,int((b-a)*.18))
                for j in list(range(lim))+list(range(len(line)-lim,len(line))):
                    if line[j]>ink.shape[1]*.28:ink[j]=0
                cnt,lab,stats,_=cv.connectedComponentsWithStats(ink,8)
                good=[j for j in range(1,cnt) if stats[j,4]>=max(3,int(w*w*0.000001)) and stats[j,3]>max(1,int(h*.00065))]
                if not good:continue
                bx=min(stats[j,0] for j in good);by=min(stats[j,1] for j in good)
                ex=max(stats[j,0]+stats[j,2] for j in good);ey=max(stats[j,1]+stats[j,3] for j in good)
                if ey-by<h*.00265:continue
                # retain original punctuation, unless removing long grid rules
                crop=im.copy();crop[grid!=0]=255
                crop=crop[max(0,by-2):min(ey+2,crop.shape[0]),max(0,bx-3):min(ex+3,crop.shape[1])]
                pad=max(2,round(crop.shape[0]*.09));crop=cv.copyMakeBorder(crop,pad,pad,pad,pad,cv.BORDER_CONSTANT,value=255)
                rec.append(cv.cvtColor(crop,cv.COLOR_GRAY2BGR));idx.append((i,key))
            out.append(row)
        if rec:
            global _ocr
            from ocr_worker import make_engine,recognize_crops
            if _ocr is None:_ocr=make_engine(threads=2)
            for start_ in range(0,len(rec),48):
                for (i,key),(s,q) in zip(idx[start_:start_+48],recognize_crops(_ocr,rec[start_:start_+48])):
                    out[i][key][2:]=[clean(s),float(q)] if str(s).strip() else ['',-1.]
        return out

def name_field(r,cell,tag):
    # Two independent readings; do not auto-break a contradictory name in the beta.
    return field(r,cell,tag,clean,True) or ''

def best(cell, norm=lambda x:x):
    opts=[(norm(q),v) for q,v in zip(cell[::2],cell[1::2]) if q]
    opts=[(q,v) for q,v in opts if q is not None and q!='']
    return max(opts,key=lambda x:x[1])[0] if opts else None

def field(r,cell,tag,norm=amount,required=False):
    """For raster pages, require both full-page and cell OCR to agree on nonempty fields.
    Text-only synthetic tests have no second pass; they cannot establish raster agreement.
    """
    if cell[0] and not cell[2] and cell[3] < 0:
        error(r,tag+' 칸 재판독 누락');return None
    if cell[2] and not cell[0]:
        error(r,tag+' 전체 페이지 판독 누락')
    opts=[(norm(q),v) for q,v in zip(cell[::2],cell[1::2]) if q]
    valid=[(q,v) for q,v in opts if q is not None and q!='']
    if cell[3] < 0:
        if required or cell[0] or cell[2]:error(r,tag+' 칸 재판독 누락')
        return None
    if not valid:
        if opts or required:error(r,tag+' 판독 불가')
        return None
    val,sc=max(valid,key=lambda x:x[1])
    normed=lambda q: tight(q) if isinstance(q,str) else q
    if len(valid)!=len(opts) or len({normed(q) for q,s in valid})>1 or any(s<.73 for q,s in valid):
        error(r,tag+' 재판독 불일치/저신뢰')
    # If a raster cell was read, the two independent passes must both exist.
    # The marker is 0 for an absent crop; cells() sets -1 on missing raster crops.
    return val


def issue_add(issues,key,reason):
    if reason not in issues.setdefault(key,[]):issues[key].append(reason)

def collect_row_issues(r,start,loc,labels):
    """Map parser field-specific errors; never include OCR values."""
    out={}
    for message in r['errors'][start:]:
        if not message.startswith(loc+' '):continue
        detail=message[len(loc)+1:]
        for label,key in sorted(labels.items(),key=lambda x:-len(x[0])):
            if detail.startswith(label):
                issue_add(out,key,detail[len(label):].strip() or '원문 확인 필요');break
    return out

def raw_cell_blank(tab,y,col,cell,dy):
    """Unmodified raster ROI plus absent page/cell readings; no grid removal."""
    if (getattr(tab,'img',None) is None or getattr(tab,'deskew_angle',None)!=0
        or cell[0] or cell[2] or source_val(tab.ts,y,*col,dy)[0]
        or clipped_token_overlap(tab.ts,y,*col,dy)):return False
    lo,hi=col
    crop=tab.img[max(0,int((y-dy)*tab.h)):min(tab.h,int((y+dy)*tab.h)),
                 max(0,int(lo*tab.w)):min(tab.w,int(hi*tab.w))]
    return bool(crop.size and int(crop.min())>=240 and int(crop.max())-int(crop.min())<=15)

def optional_evidence(r,row,issues,tab,y,cols,cell,loc,fields,dy):
    """An absent optional value is not a confirmed printed blank without pixels."""
    confirmed=[]
    for key,col in fields.items():
        if row.get(key) not in (None,'') or key in issues:continue
        if raw_cell_blank(tab,y,cols[col],cell[col],dy):
            confirmed.append(key)
        else:
            issue_add(issues,key,'원문 공란 여부 미확증')
            if tab.img is not None:error(r,loc+' 선택값 원문 공란 미확증: '+key)
    return confirmed

def verified_sum(rows,key,strict=True):
    if not strict:return sum(z.get(key) or 0 for z in rows)
    if any(key in z.get('field_issues',{}) or (z.get(key) is None and key not in z.get('confirmed_blank_fields',[])) for z in rows):return None
    return sum(z.get(key) or 0 for z in rows)


def duplicate_pages(r):
    # Never deduplicate legitimate repeated purchases. Only quarantine an *entire*
    # duplicated monthly table, including dates, card aliases, signed amounts,
    # finance charges and printed controls. Visually identical pages need review.
    found={}
    for pn in r['covered_pages']:
        rows=[z for z in r['rows'] if z['page']==pn]
        controls=tuple(sorted((c.get('metric',''),c['expected']) for c in r['checks'] if c.get('page')==pn))
        sig=tuple(tuple(tight(z.get(k) or '') for k in ('statement_month','date','merchant','card','original_amount','billed_principal','fee','billed_amount','installment','type')) for z in rows)
        if not sig or not controls:continue
        key=(sig,controls)
        if key in found:error(r,f'{found[key]}쪽·{pn}쪽 거래표 전체가 같아 중복 원본 확인 필요')
        found[key]=pn
