"""Evaluation-only candidate links, never a truth/approval manifest.

Caller supplies source-image-derived lane centers, page and SHA, and OCR date
and merchant labels. This utility checks local uniqueness; it does NOT attest
that the supplied source evidence was independently extracted or correct.
No workbook is changed. Output requires independent human review.
"""
from collections import Counter
from datetime import date
import re
import unicodedata

LANES = ('date', 'merchant', 'principal')

def _key(v):
    doc=v.get('document')
    page=v.get('page')
    day=v.get('month_day')
    merchant=v.get('merchant')
    if not isinstance(doc,str) or not re.fullmatch('[0-9a-f]{64}',doc):return None
    if type(page) is not int or page<1:return None
    if not isinstance(day,str) or not re.fullmatch(r'\d{2}-\d{2}',day):return None
    try: date(2000,int(day[:2]),int(day[3:]))  # permit leap day
    except ValueError:return None
    if not isinstance(merchant,str):return None
    merchant=''.join(unicodedata.normalize('NFKC',merchant).split()).casefold()
    if not merchant:return None
    return (doc,page,day,merchant)

def candidate_links(rows, witnesses):
    """Return unverified candidates; input coordinates are ORIGINAL pixels."""
    def frame(w):
        # Frame metadata and position remain evidence of a possible collision
        # even if a witness has incomplete labels or lane anchors.
        doc,page=w.get('document'),w.get('page')
        height,image_sha,y=w.get('height'),w.get('image_sha256'),w.get('center_y')
        if not isinstance(doc,str) or not re.fullmatch('[0-9a-f]{64}',doc):return None
        if type(page) is not int or page<1:return None
        if type(height) is not int or height<=0 or type(y) is not int or not 0<=y<height:return None
        if not isinstance(image_sha,str) or not re.fullmatch('[0-9a-f]{64}',image_sha):return None
        return (doc,page,image_sha,height,y)
    def valid(w):
        if _key(w) is None or frame(w) is None:return False
        height,y=w['height'],w['center_y']
        anchors=w.get('lane_centers')
        if not isinstance(anchors,dict) or set(anchors)!=set(LANES):return False
        for vals in anchors.values():
            if not isinstance(vals,list) or len(vals)!=1 or type(vals[0]) is not int:return False
            if not 0<=vals[0]<height or abs(vals[0]-y)>.0045*height:return False
        orphan=w.get('orphan_centers')
        if not isinstance(orphan,list):return False
        if any(type(v) is not int or not 0<=v<height or abs(v-y)<=.0065*height for v in orphan):return False
        return True
    # Count even invalid same-key witnesses: ambiguity cannot be suppressed.
    rk=Counter(_key(r) for r in rows)
    wk=Counter(_key(w) for w in witnesses)
    def coord(w):
        return (w.get('document'),w.get('page'),w.get('image_sha256'),w.get('center_y'))
    ids=Counter(coord(w) for w in witnesses if valid(w))
    page_frames={}
    for w in witnesses:
        f=frame(w)
        if f is not None:page_frames.setdefault(f[:2],set()).add(f[2:4])
    candidates={}
    for w in witnesses:
        k=_key(w)
        if k is None or not valid(w) or rk[k]!=1 or wk[k]!=1 or ids[coord(w)]!=1:continue
        if len(page_frames.get(coord(w)[:2],()))!=1:continue
        # Nearby source centers even with different labels are ambiguous.
        if any(other is not w and frame(other) is not None
               and frame(other)[:4]==frame(w)[:4]
               and abs(other['center_y']-w['center_y'])<=.0065*w['height'] for other in witnesses):continue
        candidates[k]=w
    links=[]
    unmatched=[]
    for i,r in enumerate(rows):
        w=candidates.get(_key(r))
        if w is None:unmatched.append(i);continue
        links.append(dict(row_index=i,source_page=w['page'],source_document_sha256=w['document'],
                          source_image_sha256=w['image_sha256'],source_height=w['height'],
                          source_center_y=w['center_y'],status='unverified_candidate'))
    missing=[i for i,w in enumerate(witnesses) if _key(w) not in rk]
    return dict(format='shinhan_unverified_spatial_candidates_v1',certified=False,
                links=links,unmatched_row_indices=unmatched,missing_witness_indices=missing)
