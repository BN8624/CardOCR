"""사진의 날짜·가맹점 경계와 인쇄 행 수를 검출, 당초 OCR 문자열을 보이지 않고 재판독."""
import re
import math
from statistics import median

def _fee_boxes(pg):
    """Physical page OCR boxes only; never use a text substitution as evidence."""
    boxes=[]
    for token in pg.get('tokens',[]):
        try:
            a,b,c,d=map(float,token['box'])
            text=str(token['text']).strip()
            if not text or not all(map(math.isfinite,(a,b,c,d))):continue
            if 0<=a<c<=pg['width'] and 0<=b<d<=pg['height']:
                boxes.append((a,b,c,d,text))
        except (TypeError,ValueError,KeyError):continue
    return boxes


def _fee_aperture(row, a, cy, bounds, base, boxes, pad, *, source=None, physical_window=None):
    """Expand only a clipped fee cell, to a witnessed white separator.

    Do not expand a blank cell, cross a neighboring OCR box, or guess a digit.
    Return the unchanged nominal aperture on unaffected rows. If a visible
    edge is clipped but no safe expanded aperture exists, return None so the
    existing independent-reading check leaves the value unresolved.
    """
    import numpy as np
    w=row.shape[1]
    left,right=bounds[6]*w,bounds[7]*w
    lo,hi=max(0,round(left+.001*w)),min(w,round(right-.001*w))
    if not 0<=lo<hi<=w or not str(base).strip():return None
    ink=np.any(row<245,axis=0)
    # Same physical row: independent from the candidate numeric text.
    local=[x for x in boxes if a <= (x[1]+x[3])/2 < a+row.shape[0]
           and abs((x[1]+x[3])/2-cy)<=row.shape[0]*.40]
    own=sorted((x for x in local if left<=(x[0]+x[2])/2<right),key=lambda x:x[0])
    def norm(text):return re.sub(r'\s','',str(text))
    anchored=bool(own) and norm(' '.join(x[4] for x in own))==norm(base)
    x0=min((x[0] for x in own),default=lo);x1=max((x[2] for x in own),default=hi)
    # Actual ink crossing the cut, or source box ink outside it. The latter
    # also protects a detached sign, which need not touch the digit glyph.
    clip_l=bool(ink[max(0,lo-pad):lo].any() and ink[lo:min(w,lo+pad)].any())
    clip_r=bool(ink[max(0,hi-pad):hi].any() and ink[hi:min(w,hi+pad)].any())
    if anchored:
        if x0<lo:clip_l=clip_l or bool((row[:,max(0,math.floor(x0)):lo]<255).any())
        if x1>hi:clip_r=clip_r or bool((row[:,hi:min(w,math.ceil(x1))]<255).any())
    if not (clip_l or clip_r):return row[:,lo:hi],False
    if not anchored:return None
    # Expansion can complete an existing cut glyph, not import a digit into
    # a truly blank aperture. Require original strong ink inside an anchored
    # fee-box portion, before widening in either direction.
    if not any((row[:,max(lo,math.floor(x[0])):min(hi,math.ceil(x[2]))]<165).any()
               for x in own if max(lo,math.floor(x[0]))<min(hi,math.ceil(x[2]))):return None
    # A detector's tall rectangle is not a clipped printed digit. Inspect
    # the original pixels, bounded by the midpoints between physical rows.
    # Widen vertically only to include actual ink; do not take another row.
    old_b=a+row.shape[0]
    if any(x[1]<a-pad or x[3]>old_b+pad for x in own):
        if source is None or physical_window is None:return None
        wa,wb=physical_window
        if source.ndim!=2 or source.shape[1]!=w or not 0<=wa<=a<old_b<=wb<=source.shape[0]:return None
        lx,rx=max(0,math.floor(x0)),min(w,math.ceil(x1))
        if rx<=lx:return None
        # Exclude distant table rulings: inspect actual connected ink
        # touching the existing row, not all dark marks in a padded box.
        import cv2
        ta=max(wa,math.floor(min(x[1] for x in own)))
        tb=min(wb,math.ceil(max(x[3] for x in own)))
        if ta>=tb:return None
        bands=source[ta:tb,lx:rx]
        n,_,st,_=cv2.connectedComponentsWithStats((bands<253).astype('uint8'),8)
        ya,yb=a,old_b
        for i in range(1,n):
            t=int(st[i,cv2.CC_STAT_TOP])+ta;u=t+int(st[i,cv2.CC_STAT_HEIGHT])
            if t<old_b and u>a and (t<a or u>old_b):
                ya=min(ya,t);yb=max(yb,u)
        # Never extend a stroke beyond its own independently bounded row.
        if (ya<a and ya<=wa) or (yb>old_b and yb>=wb):return None
        na=max(wa,ya-pad) if ya<a else a
        nb=min(wb,yb+pad) if yb>old_b else old_b
        row=source[na:nb,:];a=na
    reach=max(pad*2,min(round(w*.018),round((right-left)*.35)))
    search_l=max(0,lo-reach);search_r=min(w,hi+reach)
    white=~np.any(row<255,axis=0)
    # Actual all-white vertical corridor, not the OCR boundary. The full raw
    # pixels between these cuts are retained, including faint sign fragments.
    runs=np.flatnonzero(np.diff(np.r_[0,white,0])).reshape(-1,2)
    gap=max(2,pad)
    new_l,new_r=lo,hi
    if clip_l:
        need=min(lo,math.floor(x0))
        choices=[(max(search_l,int(x)),min(need,int(y))) for x,y in runs]
        choices=[(x,y) for x,y in choices if y-x>=gap]
        if not choices:return None
        x,y=max(choices,key=lambda z:z[1]);new_l=(x+y)//2
    if clip_r:
        need=max(hi,math.ceil(x1))
        choices=[(max(need,int(x)),min(search_r,int(y))) for x,y in runs]
        choices=[(x,y) for x,y in choices if y-x>=gap]
        if not choices:return None
        x,y=min(choices,key=lambda z:z[0]);new_r=(x+y)//2
    if new_l>math.floor(x0) or new_r<math.ceil(x1) or new_l>=new_r:return None
    # Require actual separation from adjacent text, not just disjoint OCR
    # rectangles. OCR boxes often include white padding of the next cell.
    # A neighboring token center must remain outside the aperture; ink in
    # its overlap not also inside the witnessed fee-box range is ambiguous.
    for x in local:
        if x in own:continue
        center=(x[0]+x[2])/2
        if new_l<=center<new_r:return None
        ovl=max(new_l,math.floor(x[0]));ovr=min(new_r,math.ceil(x[2]))
        if ovl>=ovr:continue
        # If any strong neighboring ink lies inside our crop outside the
        # fee token span, do not assign it to the fee. A measured all-white
        # cut between centers permits harmless detector-box padding.
        if ovl<min(ovr,math.floor(x0)) and (row[:,ovl:min(ovr,math.floor(x0))]<245).any():return None
        if max(ovl,math.ceil(x1))<ovr and (row[:,max(ovl,math.ceil(x1)):ovr]<245).any():return None
    crop=row[:,new_l:new_r]
    if not (crop<165).any():return None
    return crop,True

def _review_fee_crop(image, bounds, window, boxes, pad):
    """A separate review-only crop, never a monetary confirmation witness."""
    import numpy as np
    if window is None:return None
    wa,wb=window
    h,w=image.shape
    lo,hi=round(bounds[6]*w),round(bounds[7]*w)
    if not 0<=wa<wb<=h or not 0<=lo<hi<=w:return None
    # Do not import any ink from adjacent OCR token boxes or rows.
    for x0,y0,x1,y1,_ in boxes:
        if y1<=wa or y0>=wb or x1<=lo or x0>=hi:continue
        if not (lo<=x0<x1<=hi and wa<=y0<y1<=wb):return None
    cell=image[wa:wb,lo:hi]
    if not (cell<165).any():return None
    # Raw pixels are retained; a clean perimeter keeps nearby text out.
    ys,xs=np.where(cell<255)
    if xs.min()<pad or xs.max()>=cell.shape[1]-pad or ys.min()<pad or ys.max()>=cell.shape[0]-pad:return None
    return cell.copy()


def measure(pg, line_info, bounds, top, end, engine):
    import cv2
    import numpy as np
    from ocr_worker import recognize_crops
    image=cv2.imread(str(pg['image_path']),cv2.IMREAD_GRAYSCALE)
    if image is None or image.shape!=(pg['height'],pg['width']):
        raise ValueError('농협 재판독 원본 이미지를 열지 못했습니다.')
    h,w=image.shape
    # Independent date-ink projection. Require nonempty 원금 channel at same height;
    # a blank 이용금액 is legitimately possible for fee-waiver notices.
    xa=int(w*(bounds[1]-.038));xb=int(w*(bounds[1]-.009))
    v=((image[:,xa:xb]<165).sum(1) >= max(3,int(w*.0014))).astype('uint8')[:,None]
    v=cv2.morphologyEx(v,cv2.MORPH_CLOSE,np.ones((max(2,int(h*.0012)),1),np.uint8))[:,0]
    edges=np.flatnonzero(np.diff(np.r_[0,v,0])).reshape(-1,2)
    centers=[]
    for a,b in edges:
        y=(a+b)/(2*h)
        if not top < y < end or not .0032 < (b-a)/h < .014:continue
        if (image[a:b,int(w*(bounds[5]+.006)):int(w*(bounds[6]-.002))]<160).sum()<max(7,h*w*.000002):continue
        centers.append(y)
    crops=[]; index=[]; alternate={}
    for j,(y,leftcell,base) in enumerate(line_info):
        cy=leftcell['y'] if leftcell is not None else y
        g=image[max(0,int((cy-.00615)*h)):min(h,int((cy+.00615)*h)+1),:]
        # Find an actual interword space, not an arbitrary fixed x crop.
        left=leftcell['left'] if leftcell else bounds[1]-.044
        pred=(left+.041)*w if left < bounds[1]-.019 else (bounds[1]-.004)*w
        v=(g<165).sum(0)>max(1,round(g.shape[0]*.045))
        white=np.flatnonzero(np.diff(np.r_[0,~v,0])).reshape(-1,2)
        possible=[(a,b) for a,b in white if abs((a+b)/2-pred)<w*.008 and b-a>=w*.002]
        if not possible:continue
        a,b=max(possible,key=lambda ab:min(ab[1]-ab[0],w*.011)-.55*abs((ab[0]+ab[1])/2-pred))
        cut=(a+b)//2
        right=int((bounds[2]-.002)*w)
        for field,lo,hi in [('day',int((bounds[0]+.003)*w),cut),('merchant',cut,right)]:
            crop=g[:,max(0,lo):min(w,hi)]
            # bound by ink and keep a margin with no nearby grid or preceding digit
            ys,xs=np.where(crop<165)
            if not xs.size:continue
            pad=max(2,round(h*.0007))
            x0,x1=max(0,xs.min()-pad),min(crop.shape[1],xs.max()+pad+1)
            crop=crop[:,x0:x1].copy()
            crop=cv2.copyMakeBorder(crop,1,1,pad,pad,cv2.BORDER_CONSTANT,value=255)
            crops.append(cv2.cvtColor(crop,cv2.COLOR_GRAY2BGR));index.append((j,field))
            if field=='merchant':alternate[j]=(cy,left,min(right,lo+x1+pad))
    fee_boxes=_fee_boxes(pg)
    row_y=[(left['y'] if left is not None else y)*h for y,left,_ in line_info]
    pitch=[b-a for a,b in zip(row_y,row_y[1:]) if 0<b-a<=h*.035]
    half=median(pitch)/2 if pitch else h*.0055
    # Adjacent actual physical row centers delimit the largest safe band.
    fee_windows=[]
    for j,y in enumerate(row_y):
        above=(row_y[j-1]+y)/2 if j else y-half
        below=(row_y[j+1]+y)/2 if j+1<len(row_y) else y+half
        a=max(0,round(y-h*.0055));b=min(h,round(y+h*.0055))
        wa=max(0,math.ceil(max(above,y-half,top*h)))
        wb=min(h,math.floor(min(below,y+half,end*h)))
        fee_windows.append((wa,wb) if wa<=a<b<=wb else None)
    # Read signed monetary cells directly from grayscale with margins intact.
    # Do not erase rules or force numeric alphabets: a lost minus changes a refund.
    for j,(y,leftcell,base) in enumerate(line_info):
        cy=leftcell['y'] if leftcell else y
        for field,k in [('original',2),('principal',5),('fee',6),('install',4)]:
            lo,hi=round((bounds[k]+.001)*w),round((bounds[k+1]-.001)*w)
            a,b=max(0,round((cy-.0055)*h)),min(h,round((cy+.0055)*h))
            pad=max(2,round(h*.0007))
            expanded=False
            if field=='fee':
                proof=_fee_aperture(image[a:b,:],a,cy*h,bounds,base['fee'],fee_boxes,pad,source=image,physical_window=fee_windows[j])
                if proof is None:continue
                crop,expanded=proof
            else:crop=image[a:b,max(0,lo):min(w,hi)]
            if crop.size==0:continue
            # A revised aperture retains every non-white source pixel. For
            # unaffected cells preserve the existing crop byte-for-byte.
            ys,xs=np.where(crop<(255 if expanded else 165))
            if not xs.size:continue
            crop=crop[max(0,ys.min()-pad):min(crop.shape[0],ys.max()+pad+1),
                      max(0,xs.min()-pad):min(crop.shape[1],xs.max()+pad+1)].copy()
            crop=cv2.copyMakeBorder(crop,pad,pad,pad,pad,cv2.BORDER_CONSTANT,value=255)
            crops.append(cv2.cvtColor(crop,cv2.COLOR_GRAY2BGR));index.append((j,field))
    vals=[]
    for s in range(0,len(crops),32):
        vals+=recognize_crops(engine,crops[s:s+32])
    result=[{} for _ in line_info]
    for (idx,field),v in zip(index,vals):result[idx][field]=v
    # Missing or disagreeing fee reads get a fresh full-lane OCR candidate.
    # Retain this separately from existing acceptance inputs at all times.
    from nh_parser import amount
    review_crops=[]; review_indices=[]
    for j,(y,leftcell,base) in enumerate(line_info):
        primary=amount(base.get('fee',''))
        previous,score=result[j].get('fee',('',0))
        if primary is not None and score>=.75 and amount(previous)==primary:continue
        crop=_review_fee_crop(image,bounds,fee_windows[j],fee_boxes,max(2,round(h*.0007)))
        if crop is None:continue
        crop=cv2.copyMakeBorder(crop,3,3,3,3,cv2.BORDER_CONSTANT,value=255)
        review_crops.append(cv2.cvtColor(crop,cv2.COLOR_GRAY2BGR));review_indices.append(j)
    from pipeline_errors import OCRFatalError
    for start in range(0,len(review_crops),32):
        try: values=recognize_crops(engine,review_crops[start:start+32])
        except OCRFatalError:
            # Optional review hint failure must not discard proven rows.
            break
        for j,(st,score) in zip(review_indices[start:start+32],values):
            if score>=.85 and amount(st) is not None:
                result[j]['fee_review_candidate']=(st,score)
    # Third read sees a differently padded joint date+merchant crop. Keep ties
    # unresolved: normalization ignores spacing/case, not Hangul or digits.
    def norm(s):return re.sub(r'\s','',str(s)).casefold()
    third=[]; keys=[]
    for j,(cy,left,right) in alternate.items():
        if norm(result[j].get('merchant',('',0))[0])==norm(line_info[j][2]['merchant']):continue
        cut=image[max(0,int((cy-.0066)*h)):min(h,int((cy+.0066)*h)),max(0,int((left-.001)*w)):min(w,right+3)]
        if cut.size==0:continue
        # Mild local contrast change, no character substitutions or corpus lookup.
        cut=cv2.normalize(cut,None,0,255,cv2.NORM_MINMAX)
        cut=cv2.copyMakeBorder(cut,2,2,5,5,cv2.BORDER_CONSTANT,value=255)
        third.append(cv2.cvtColor(cut,cv2.COLOR_GRAY2BGR));keys.append(j)
    for j,(s,score) in zip(keys,recognize_crops(engine,third)):
        m=re.match(r'^\s*\d{1,2}\s*[/.-]\s*\d{2}(.*)$',s)
        if m:result[j]['third_merchant']=(m.group(1).strip(),score)
    return {'readings':result,'printed_rows':len(centers),'centers':centers}


def reread_printed_total(pg, y, bounds, engine):
    """Independent source crop of the printed final principal/fee cells."""
    import cv2
    from ocr_worker import recognize_crops
    image=cv2.imread(str(pg['image_path']),cv2.IMREAD_GRAYSCALE)
    if image is None or image.shape!=(pg['height'],pg['width']):return []
    h,w=image.shape
    a,b=max(0,round((y-.0055)*h)),min(h,round((y+.0055)*h))
    crops=[]
    for k in (5,6):
        lo,hi=round((bounds[k]+.001)*w),round((bounds[k+1]-.001)*w)
        crop=image[a:b,max(0,lo):min(w,hi)]
        if crop.size==0:return []
        crops.append(cv2.cvtColor(crop,cv2.COLOR_GRAY2BGR))
    return recognize_crops(engine,crops)
