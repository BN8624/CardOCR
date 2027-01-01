"""KB physical-row inventory from source grayscale foreground, not OCR counts.

Conservative independent evidence: mandatory lane bands must match bijectively.
Optional numeric lanes cannot contain unmatched ink bands. A narrowly bounded
printed subtotal may only follow the last transaction; it cannot hide orphaned
rows or split the transaction inventory.
"""
from statistics import median
import math

def bands(tab,col,top,bottom):
    import cv2,numpy as np
    h,w=tab.img.shape
    l,r=round(col[0]*w),round(col[1]*w)
    a,b=round(top*h),round(bottom*h)
    if not 0<=l<r<=w or not 0<=a<b<=h:return None
    raw=tab.img[a:b,l:r]
    ink=(raw<180).astype('uint8')
    # Remove only near lane-width horizontal rules, not glyph strokes.
    horizontal=cv2.morphologyEx(ink,cv2.MORPH_OPEN,np.ones((1,max(12,round(.75*(r-l)))),np.uint8))
    ink=ink-horizontal
    _,_,stats,_=cv2.connectedComponentsWithStats(ink,8)
    glyphs=[(y,y+gh) for x,y,gw,gh,area in stats[1:]
            if gh>=max(2,round(h*.0015)) and area>=max(3,round(w*h*.000002))]
    ranges=[]
    for start,end in sorted(glyphs):
        if ranges and start<=ranges[-1][1]+max(1,round(h*.001)):
            ranges[-1][1]=max(ranges[-1][1],end)
        else:ranges.append([start,end])
    if any(end-start>h*.019 for start,end in ranges):return None
    return [(a+(start+end)/2)/h for start,end in ranges if end-start>=h*.0025]

def inventory(tab,cols,top,bottom,ys,mandatory,optional,subtotal=None):
    if tab.img is None or tab.deskew_angle!=0 or not ys or ys!=sorted(set(ys)):return None
    # Date/merchant and the two printed amounts all need independent pixel
    # bands. Payment and original amounts retain separate semantic lanes.
    raw={k:bands(tab,cols[k],top,bottom) for k in (*mandatory,*optional)}
    if any(v is None for v in raw.values()):return None
    def match(a,b):return abs(a-b)<=.0055
    if subtotal is not None:
        if subtotal <= ys[-1]+.007:return None
        # Subtotal is not a transaction: require no date/merchant band there.
        if any(match(y,subtotal) for k in mandatory[:2] for y in raw[k]):return None
        # All other numeric ink remains part of row inventory.
        for k in (*mandatory[2:],*optional):
            raw[k]=[y for y in raw[k] if not match(y,subtotal)]
    dates=raw[mandatory[0]]
    if len(dates)!=len(ys) or any(not match(a,b) for a,b in zip(dates,ys)):return None
    for k in mandatory[1:]:
        v=raw[k]
        if len(v)!=len(dates) or any(not match(a,b) for a,b in zip(dates,v)):return None
    for k in optional:
        if any(sum(match(y,v) for v in dates)!=1 for y in raw[k]):return None
    ids=[round(y*tab.h) for y in dates]
    return ids if len(set(ids))==len(ids) else None

def trailing_ink(tab,cols,top,bottom,lanes):
    if bottom<=top:return False
    # OCR missing a whole transaction/adjustment date must not make the
    # intervening region look empty. Any strong foreground numeric band in
    # these data lanes outside the declared table triggers review.
    for k in lanes:
        v=bands(tab,cols[k],top,bottom)
        if v is None or v:return True
    return False


def total_boundary(tab,cols,y,lanes):
    # Require a single physical printed amount band precisely at the
    # declared closing line; no overlapping orphan in the excluded margin.
    for k in lanes:
        v=bands(tab,cols[k],max(0,y-.0085),min(1,y+.0085))
        if v is None or len(v)!=1 or abs(v[0]-y)>.004:return False
        # Compare the physical ink envelope against the original OCR token
        # bounds, not just its center. Overlapping glyph extensions outside
        # the claimed total cell are a veto; fully co-located pixels still
        # require the ordinary full-page/independent crop OCR check.
        import cv2,numpy as np
        h,w=tab.img.shape;lo,hi=cols[k]
        tokens=[t for t in tab.ts if lo<=t['x']<hi and abs(t['y']-y)<.0055]
        if not tokens:return False
        a,b=round((y-.014)*h),round((y+.014)*h)
        l,r=round(lo*w),round(hi*w)
        raw=(tab.img[a:b,l:r]<180).astype('uint8')
        if not raw.size:return False
        raw-=cv2.morphologyEx(raw,cv2.MORPH_OPEN,np.ones((1,max(12,round(.75*(r-l)))),np.uint8))
        margin=max(1,round(h*.0006))
        u=max(0,math.floor(min(t['y0'] for t in tokens)*h)-a-margin)
        v=min(len(raw),math.ceil(max(t['y1'] for t in tokens)*h)-a+margin)
        if int(raw[:u].sum()+raw[v:].sum())>=max(4,round(w*h*.000004)):return False
        # Inspect the parts of the closing line aperture which are outside
        # the actual glyph band separately. A near-touching orphan must not
        # merge into a single wider band and masquerade as a valid total.
        for a,b in ((max(0,y-.014),max(0,y-.0055)),(min(1,y+.0055),min(1,y+.014))):
            outside=bands(tab,cols[k],a,b)
            if outside is None or outside:return False
    return True
