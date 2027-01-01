"""Conservative physical-row veto for ruled 11-column synthetic Hyundai layouts.
Never extracts or repairs text. Geometry is not evidence of numeric correctness.
"""
import re
from pathlib import Path
def witness(pg, role=None):
 import cv2,numpy as np
 from hyundai_grid import grid,_runs
 if not pg.get('image_path'): return None
 im=cv2.imdecode(np.fromfile(pg['image_path'],dtype='uint8'),cv2.IMREAD_GRAYSCALE)
 if im is None or im.shape!=(pg['height'],pg['width']):return None
 layout=grid(im)
 if not layout:return None
 bands,_=layout
 h0,w0=im.shape
 img=cv2.resize(im,(1000,round(h0*1000/w0)),interpolation=cv2.INTER_AREA)
 h,w=img.shape
 xs=[(max(0,round(a*w/w0)+2),min(w,round(b*w/w0)-2)) for a,b in bands]
 def xpos(t):
  a,b,c,d=t['box'];return (a+c)/2/w0,(b+d)/2/h0
 ts=pg.get('tokens',[])
 heads=[xpos(t)[1] for t in ts if t['text'].strip()=='이용일']
 totals=[xpos(t)[1] for t in ts if re.search(r'총합계\s*\d+\s*건',t['text'].replace(' ',''))]
 if role is None:
  if len(heads)!=1 or len(totals)!=1 or heads[0]>=totals[0]:return None
 else:
  if role not in ("start","middle","end","single") or len(heads)>1 or len(totals)>1:return None
  if role in ("start","single") and len(heads)!=1:return None
  if role in ("end","single") and len(totals)!=1:return None
  if role in ("start","middle") and totals:return None
  if heads and totals and heads[0]>=totals[0]:return None
 lower=heads[0] if heads else 0
 upper=totals[0] if totals else 1
 mask=(img<195).astype('uint8')
 rule_mask=(img<235).astype("uint8")
 hor=cv2.morphologyEx(rule_mask,cv2.MORPH_OPEN,np.ones((1,24),np.uint8))
 # Independent multi-column horizontal rule evidence, not the extractor's y list.
 votes=np.zeros(h,dtype=int)
 for l,r in xs:
  if r<=l:return None
  votes+=(hor[:,l:r].mean(1)>.55)
 rules=[]
 for a,b in _runs(votes>=8,3):
  y=(a+b-1)/2
  if lower*h<y<upper*h:rules.append(y)
 if len(rules)<2:return None
 # Last physical rule must begin the terminal summary, not a guessed pitch.
 if totals and not 0<totals[0]*h-rules[-1]<h*.115:return None
 if role is not None:
  # Without a printed header or terminal total, require enclosed ruled rows.
  # A transaction-like ink lane outside the first/last horizontal rule is
  # counterevidence even if the OCR missed every token of the clipped row.
  low_gap=lower+.012 if heads else lower
  high_gap=upper-.012 if totals else upper
  for top,bottom in ((round(low_gap*h),round(rules[0]-.003*h)),
                     (round(rules[-1]+.003*h),round(high_gap*h))):
   if bottom<=top:continue
   lane_hits=0
   for j in (0,2,3,8):
    l,r=xs[j];m=mask[top:bottom,l:r]
    if any(.003*h<=b-a<=.04*h for a,b in _runs(m.sum(1)>=max(2,round((r-l)*.025)),3)):
     lane_hits+=1
   if lane_hits:return None
  # Every exact printed date token inside the transaction date lane must
  # occupy a directly enclosed source band (never infer a missing boundary).
  from hyundai_parser import _date
  l,r=bands[0]
  for token in ts:
   a,b,c,d=token['box']; x=(a+c)/2; y=(b+d)/2/h0*h
   if l<=x<=r and lower*h<y<upper*h and _date(token['text']) and not rules[0]<y<rules[-1]:
    return None
 rows=[]
 for a,b in zip(rules,rules[1:]):
  if not .018*h<=b-a<=.115*h:return None
  ya,yb=round(a+max(3,h*.0025)),round(b-max(3,h*.0025))
  if yb<=ya:return None
  # Each independent source lane must have a coherent text-height band.
  def lane(j):
   l,r=xs[j];m=mask[ya:yb,l:r]
   v=m.sum(1)>=max(2,round((r-l)*.035))
   return [(ya+x,ya+y) for x,y in _runs(v,3) if .003*h<=y-x<=.04*h]
  lanes=[lane(j) for j in (1,2,3,8)]
  # Missing or multiple bands is ambiguous, never silently skipped.
  if sum(bool(v) for v in lanes)<3 or any(len(v)>1 for v in lanes):return None
  centers=[(v[0][0]+v[0][1])/2 for v in lanes if v]
  if max(centers)-min(centers)>.009*h:return None
  rows.append(dict(center=float((a+b)/2/h),top=float(a/h),bottom=float(b/h),id=f"{pg['page']}:{round(a/h*100000)}"))
 return rows
def verify(pg,extracted):
 w=witness(pg)
 if w is None:return False
 h=pg['height']
 # extracted are *transaction* grid rows, independently classified by parser.
 ys=[r['y']/h for r in extracted]
 if len(ys)!=len(w):return False
 return all(a['top']-.002<=y<=a['bottom']+.004 for a,y in zip(w,ys))
