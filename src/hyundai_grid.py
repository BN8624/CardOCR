"""Recover ruled rows/cells from a rendered Hyundai eleven-column detail table.

Rule positions, glyph templates and page content are recomputed per input; no
statement data or specimen-specific coordinates/amounts are distributed.
"""
from statistics import median
from pathlib import Path
import re
import unicodedata

def txt(t):
    return unicodedata.normalize('NFKC',str(t)).strip()

def _runs(v, gap=1):
    import numpy as np
    a=np.flatnonzero(v)
    return [(int(k[0]),int(k[-1]+1)) for k in np.split(a,np.flatnonzero(np.diff(a)>gap)+1) if len(k)]

def grid(gray):
    import numpy as np, cv2
    h,w=gray.shape
    # Connected horizontal strokes, not dense paragraph text.
    small=cv2.resize(gray,(900,round(h*900/w)),interpolation=cv2.INTER_AREA)
    hs,ws=small.shape
    m=(small<245).astype('uint8')
    m=cv2.morphologyEx(m,cv2.MORPH_OPEN,np.ones((1,10),np.uint8))
    sy=_runs(m.sum(1)>ws*.38,gap=3)
    cand=[]
    for lo,hi in sy:
        y=round((lo+hi-1)*.5*h/hs)
        v=(gray[max(0,y-round(h*.0028)):y+round(h*.0028)+1].min(0)<244).astype('uint8')
        v=cv2.morphologyEx(v[None,:],cv2.MORPH_CLOSE,np.ones((1,max(3,round(w*.0035))),np.uint8))[0]
        runs=[r for r in _runs(v) if r[1]-r[0]>w*.012]
        if len(runs)!=11:continue
        widths=[b-a for a,b in runs]
        if not (widths[2]>widths[0]*1.5 and widths[3]>widths[4]*1.4 and widths[7]>widths[5]*1.2 and runs[-1][1]-runs[0][0]>.55*w):continue
        cand.append((y,runs))
    if not cand:return None
    bands=[tuple(round(median(a[1][i][j] for a in cand)) for j in [0,1]) for i in range(11)]
    # Require at least several columns agreeing with a segmented grid. Allows
    # broken/faint rules but rejects solid summary and footer rules.
    ys=[]
    for lo,hi in sy:
        y=round((lo+hi-1)*.5*h/hs)
        v=gray[max(0,y-round(h*.0025)):y+round(h*.0025)+1].min(0)<244
        ink=sum(v[a+2:b-2].mean()>.6 for a,b in bands)
        gaps=sum(v[b+2:c-2].mean()<.47 for (_,b),(c,_) in zip(bands,bands[1:]) if c-b>6)
        if ink>=7 and gaps>=6:ys.append(y)
    if not ys: return None
    return bands,ys

def _readable_lines(gray, region):
    import cv2, numpy as np
    a,b,c,d=region
    im=gray[b:d,a:c]
    if not im.size:return []
    dark=im<200
    yr=_runs(dark.sum(1)>=max(2,int((c-a)*.018)),gap=max(3,round(gray.shape[0]*.0017)))
    lines=[]
    for t,z in yr:
        if z-t<max(4,gray.shape[0]*.0034):continue
        xs=np.flatnonzero(dark[max(0,t-1):z+1].sum(0)>0)
        if not len(xs):continue
        l,r=int(xs[0]),int(xs[-1]+1)
        glyph=im[max(0,t-1):min(len(im),z+1),max(0,l-1):min(im.shape[1],r+1)].copy()
        # All-black rule fragments or large dust marks are not text.
        if glyph.size<16 or glyph.shape[1]>glyph.shape[0]*35:continue
        p=max(2,round((z-t)*.13)); glyph=cv2.copyMakeBorder(glyph,p,p,p,p,cv2.BORDER_CONSTANT,value=255)
        lines.append((cv2.cvtColor(glyph,cv2.COLOR_GRAY2BGR), a+(l+r)/2,b+(t+z)/2))
    return lines

def _primary(pg,x1,y1,x2,y2):
    ts=[]
    for t in pg['tokens']:
        a,b,c,d=t['box'];x=(a+c)/2;y=(b+d)/2
        if x1<=x<x2 and y1<=y<y2:
            ts.append((y,x,txt(t['text']),t.get('score',0)))
    return [t[2] for t in sorted(ts)]

def extract(pg,engine):
    """Return all geometric rows and dual reads; refuses unknown rule structures."""
    import cv2, numpy as np
    from PIL import Image
    from ocr_worker import recognize_crops
    path=Path(pg['image_path'])
    with Image.open(path) as image: gray=np.asarray(image.convert('L'))
    h,w=gray.shape
    if (w,h)!=(pg['width'],pg['height']):raise ValueError('렌더와 문자 좌표의 크기 불일치')
    gg=grid(gray)
    if not gg:return []
    bands,ys=gg
    deltas=[b-a for a,b in zip(ys,ys[1:]) if .022*h<b-a<.11*h]
    fallback=median(deltas) if deltas else .05*h
    result=[];allcrops=[];keys=[];seen={}
    for no,ya in enumerate(ys):
        yb=ys[no+1] if no+1<len(ys) else ya+fallback
        if yb-ya>.115*h:yb=ya+fallback # terminal row before unruled footer
        if not .018*h<=yb-ya<=.115*h:continue
        ya,yb=round(ya+.003*h),min(h,round(yb-.0025*h))
        row={'page':pg['page'],'y':int(ya),'cells':[]}
        for j,(a,b) in enumerate(bands):
            left=bands[j-1][1] if j else a-(bands[1][0]-b)*.5
            right=bands[j+1][0] if j+1<len(bands) else b+(a-bands[j-1][1])*.5
            x1,x2=round((a+left)/2),round((b+right)/2)
            pri=_primary(pg,x1,ya,x2,yb)
            cell={'primary':pri,'crops':[]}
            for im,_,_ in _readable_lines(gray,(x1,ya,x2,yb)):
                # exact image matches only (e.g. digital scan of repeated 0).
                k=im.shape,im.tobytes()
                if k not in seen:
                    seen[k]=len(allcrops);allcrops.append(im)
                cell['crops'].append(seen[k])
            row['cells'].append(cell)
        result.append(row)
    reads=[]
    for k in range(0,len(allcrops),80):
        reads.extend(recognize_crops(engine,allcrops[k:k+80]))
    for row in result:
        for cell in row['cells']:
            cell['secondary']=[reads[i] for i in cell.pop('crops')]
    return result
