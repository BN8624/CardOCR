"""사진의 날짜·가맹점 경계와 인쇄 행 수를 검출, 당초 OCR 문자열을 보이지 않고 재판독."""
import re
from statistics import median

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
    # Read signed monetary cells directly from grayscale with margins intact.
    # Do not erase rules or force numeric alphabets: a lost minus changes a refund.
    for j,(y,leftcell,base) in enumerate(line_info):
        cy=leftcell['y'] if leftcell else y
        for field,k in [('original',2),('principal',5),('fee',6)]:
            lo,hi=round((bounds[k]+.001)*w),round((bounds[k+1]-.001)*w)
            a,b=max(0,round((cy-.0055)*h)),min(h,round((cy+.0055)*h))
            crop=image[a:b,max(0,lo):min(w,hi)]
            if crop.size==0:continue
            ys,xs=np.where(crop<165)
            if not xs.size:continue
            pad=max(2,round(h*.0007))
            crop=crop[max(0,ys.min()-pad):min(crop.shape[0],ys.max()+pad+1),
                      max(0,xs.min()-pad):min(crop.shape[1],xs.max()+pad+1)].copy()
            crop=cv2.copyMakeBorder(crop,pad,pad,pad,pad,cv2.BORDER_CONSTANT,value=255)
            crops.append(cv2.cvtColor(crop,cv2.COLOR_GRAY2BGR));index.append((j,field))
    vals=[]
    for s in range(0,len(crops),32):
        vals+=recognize_crops(engine,crops[s:s+32])
    result=[{} for _ in line_info]
    for (idx,field),v in zip(index,vals):result[idx][field]=v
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
