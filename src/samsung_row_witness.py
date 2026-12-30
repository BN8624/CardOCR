"""Independent row separator witness. Independent physical row witness for Samsung grid."""
import numpy as np,cv2

def separator_positions(full,groups,box):
    H,W=full.shape;s=cv2.resize(full,(1040,round(H*1040/W)),interpolation=cv2.INTER_AREA)
    ink=s<165
    regions={}
    for name,(lo,hi) in groups:
        if name in ('normal','inst'):
            arr=regions.setdefault(name,[]);arr.append((lo,hi))
    result={}
    for name,expected in regions.items():
        lo=expected[0][0];hi=expected[-1][1]
        # Independent row-separator scan across actual interior, not inferred row pitch.
        l,_,r,_=box(lo,hi,0,1);l=round(l*1040/W)+4;r=round(r*1040/W)-4
        cand=[]
        for y in range(round(lo)+5,round(hi)-4):
            bits=ink[y,l:r]
            if bits.size<100:continue
            coverage=float(bits.mean())
            bins=np.array_split(bits,12)
            dispersed=sum(float(v.mean())>=.05 for v in bins)
            runs=int(np.sum(np.diff(np.r_[False,bits,False].astype(np.int8))==1))
            if .1<=coverage<=.7 and dispersed>=10 and runs>=20:cand.append(y)
        bands=[]
        for y in cand:
            if bands and y-bands[-1][-1]<=2:bands[-1].append(y)
            else:bands.append([y])
        positions=[float(np.median(v)) for v in bands]
        # Independently count occupied text bands between observed rules.
        # This catches a visible zero-charge/no-separator extra row even if
        # the grid pitch reconstruction itself underestimated its count.
        text_y=[]
        rule_y=[float(lo),*positions,float(hi)]
        for y in range(round(lo)+3,round(hi)-2):
            if min(abs(y-v) for v in rule_y)<=2.5:continue
            if int(ink[y,l:r].sum())>=max(12,round((r-l)*.015)):
                text_y.append(y)
        text_bands=[]
        for y in text_y:
            if text_bands and y-text_bands[-1][-1]<=3:text_bands[-1].append(y)
            else:text_bands.append([y])
        text_centers=[float(np.median(v)) for v in text_bands if len(v)>=3]
        placement=[sum(a<x<b for x in text_centers) for a,b in expected]
        result[name]={'positions':positions,'expected_internal':[float(y) for _,y in expected[:-1]],'text_band_centers':text_centers,
          'match':len(positions)==len(expected)-1 and all(abs(x-y)<=2.0 for x,y in zip(positions,[float(y) for _,y in expected[:-1]]))
          and len(text_centers)==len(expected) and all(v==1 for v in placement)}
    return result

def validate_witness(grid):
    w=grid.get('physical_row_witness')
    if not isinstance(w,list) or not grid.get('physical_separator_verified'):return False
    ids=[v.get('physical_row_id') for v in w]
    actual=[v.get('physical_row_id') for v in grid.get('rows',[]) if v.get('group') in ('normal','inst')]
    return bool(ids and all(isinstance(v,str) and v for v in ids) and len(set(ids))==len(ids) and actual==ids)
