"""Local image-only supplement for the narrow Samsung fax/detail-table layout.
No reference workbook or fixture is read. Geometric inference requires visible rules.
"""
from pathlib import Path
from statistics import median
import re
import unicodedata

# Cell edges on the printed form (relative to table, NOT to image or row number).
COLS = [
 ('date',0,.049),('card',.049,.115),('merchant',.115,.343),
 ('original',.343,.419),('sale',.42,.489),('installment',.491,.531),
 ('principal',.533,.613),('fee',.616,.682),('balance',.682,.750),
 ('benefit',.753,.825),('benefit_amount',.825,.904),('point_type',.904,.946),('points',.946,1.0)
]
def rectified(im):
    import numpy as np,cv2
    H,W=im.shape
    s=cv2.resize(im,(1040,round(H*1040/W)),interpolation=cv2.INTER_AREA)
    h,w=s.shape; bw=(s<165).astype('uint8')
    def matrix(a):return np.float32([[1,0,0],[-a,1,0]])
    def quality(a):
        # Straight header/subtotal rules are sharper when deskewed. Do not use text as row evidence.
        m=cv2.warpAffine(bw[0:min(h,850)],matrix(a),(w,min(h,850)),flags=cv2.INTER_NEAREST)
        horiz=cv2.morphologyEx(m,cv2.MORPH_OPEN,np.ones((1,27),'uint8'))[65:800,50:940]
        proj=horiz.mean(1)
        return np.sort(proj)[-8:].sum()
    coarse=max(np.arange(-.035,.0351,.0025),key=quality)
    slope=max(np.arange(coarse-.0025,coarse+.0026,.00025),key=quality)
    des=cv2.warpAffine(bw,matrix(slope),(w,h),flags=cv2.INTER_NEAREST)
    hm=cv2.morphologyEx(des,cv2.MORPH_OPEN,np.ones((1,22),'uint8'))
    profile=hm[:,45:950].mean(1); dark=des[:,67:910].mean(1)
    peaks=[]
    for y in range(int(.045*h),int(.83*h)):
        if profile[y]>.25 and profile[y]==profile[max(0,y-3):y+4].max() and (not peaks or y-peaks[-1]>4): peaks.append(y)
    cand=[]
    for j in range(len(peaks)-5):
        a,b,c,d,e,f=peaks[j:j+6]
        if not 28<=b-a<=43 or not 14<=d-c<=23 or not 14<=f-e<=23:continue
        if c-b<12 or e-d<12:continue
        if j+6>=len(peaks):continue
        g=peaks[j+6]
        if not 22<=g-f<=34:continue
        spacing=median([d-c,f-e])
        def count(lo,hi):
            options=[]
            for n in range(max(1,int((hi-lo)/22)),round((hi-lo)/15)+1):
                pitch=(hi-lo)/n
                if not 15.5<=pitch<=20.8:continue
                vv=[max(dark[round(lo+i*pitch)-2:round(lo+i*pitch)+3]) for i in range(1,n)]
                # Actual row count must predict each printed dotted line, not just the final boundary.
                options.append((np.mean(vv) if vv else .16,n))
            return max(options)[1] if options else 0
        ns=[count(b,c),count(d,e)]
        if not all(1<=v<=120 for v in ns):continue
        if max(abs((c-b)/ns[0]-spacing),abs((e-d)/ns[1]-spacing))>2.4:continue
        cand.append((a,b,c,d,e,f,g,ns))
    if len(cand)!=1:raise ValueError('페이지에서 삼성 명세서의 머리글·일시불·할부·최종합계 경계를 확인할 수 없습니다.')
    a,b,c,d,e,f,g,ns=cand[0]
    # Outer edges supported over multiple solid rows, tolerating a fax page shifted horizontally.
    def edges(y):
        u=np.where(des[y-5:y+6,:].any(0))[0];u=u[(u>=43)&(u<932)]
        return int(u[0]),int(u[-1]+1)
    top=tuple(median(v) for v in zip(edges(a),edges(b)))
    bot_left=median(edges(y)[0] for y in (e,f,g));bot=(bot_left,bot_left+top[1]-top[0])
    if not 780<top[1]-top[0]<955 or not 780<bot[1]-bot[0]<955:raise ValueError('삼성 상세표 가로 폭을 확인하지 못했습니다.')
    scale=W/w
    full=cv2.warpAffine(im,matrix(slope),(W,H),borderValue=255)
    def box(y0,y1,x0,x1):
        y=(y0+y1)*.5; uy=(y-a)/(g-a)
        left=(1-uy)*top[0]+uy*bot[0];right=(1-uy)*top[1]+uy*bot[1]; span=right-left
        return (round((left+x0*span)*scale),round(y0*scale),round((left+x1*span)*scale),round(y1*scale))
    def delim(start,end,n):
        seq=[start]
        for i in range(1,n):
            pred=start+i*(end-start)/n; around=round(pred)
            pos=around-2+int(np.argmax(dark[around-2:around+3]))
            # A whole dotted row is structural evidence. Poorly scanned missing rules must not be silently skipped.
            if dark[pos]<.072: raise ValueError('상세표의 점선 행 경계가 희미해 행 수를 확정할 수 없습니다.')
            seq.append(pos)
        return list(zip(seq,seq[1:]+[end]))
    groups=[('normal',r) for r in delim(b,c,ns[0])]+[('normal_total',(c,d))]+[('inst',r) for r in delim(d,e,ns[1])]+[('inst_total',(e,f)),('total',(f,g))]
    return full,box,a,b,groups,slope

def printed_horizontal_rule(full, bounds, y, h):
    """Witness a thin row rule across both neighboring columns, not a glyph.

    Coordinates are in the unmodified rectified source. No pixels are erased.
    A stroke touching the cell edge remains a veto unless this independent
    cross-column geometry proves the component is confined to the row rule.
    """
    left,top,right,bottom=bounds
    ch,cw=bottom-top,right-left
    if h>2 or not (y<2 or y+h>ch-2):return False
    margin=max(12,round(cw*.5))
    if left<margin or right+margin>full.shape[1]:return False
    for yy in range(top+y,top+y+h):
        row=full[yy]
        a=row[left-margin:left];b=row[left:right];c=row[right:right+margin]
        if (len(a)==margin and len(c)==margin
                and (a<245).mean()>=.75 and (b<245).mean()>=.80
                and (c<245).mean()>=.75):
            return True
    return False

def extract(page, engine):
    import cv2,numpy as np
    from ocr_worker import recognize_crops
    path=page.get('image_path')
    if not path or not Path(path).is_file():raise ValueError('삼성 명세서의 칸 단위 재판독용 원본 이미지가 없습니다.')
    im=cv2.imdecode(np.fromfile(path,dtype='uint8'),cv2.IMREAD_GRAYSCALE)
    if im is None or im.shape!= (page['height'],page['width']):raise ValueError('삼성 원본 이미지의 크기가 일치하지 않습니다.')
    from samsung_anchor_grid import discover,discover_cancel,cancellation_hint,legacy_anchor_conflict,AnchorEvidenceConflict,HeaderEvidenceError,recover_merged_header
    from samsung_row_witness import separator_positions
    # Existing independently verified dot-rule layouts remain authoritative.
    # Discover the alternative as comparison evidence and choose it only if
    # the legacy proof is unavailable.
    legacy=None;legacy_proof={};legacy_verified=False;legacy_error=None
    try:
        legacy=rectified(im)
        legacy_proof=separator_positions(legacy[0],legacy[4],legacy[1])
        legacy_verified=bool(legacy_proof) and all(v['match'] for v in legacy_proof.values())
    except (ValueError,IndexError) as e:legacy_error=e
    candidate=None;anchor_error=None;header_recovered=False
    try:candidate=discover(page,im)
    except HeaderEvidenceError as e:
        anchor_error=e
        if not legacy_verified:
            try:
                corrected=recover_merged_header(page,im,lambda z:recognize_crops(engine,z))
                candidate=discover(corrected,im)
                header_recovered=True
                anchor_error=None
            except ValueError as recrop_error:anchor_error=recrop_error
    except ValueError as e:anchor_error=e
    review_errors=[]
    anchored=None
    if legacy_verified or (legacy is not None and candidate is None):
        full,box,a,b,groups,slope=legacy
        separators=legacy_proof;physical_separator_verified=legacy_verified
        if candidate is not None and legacy_anchor_conflict(groups,candidate):
            review_errors.append('기존 점선 증거와 독립 날짜/원금 행 후보 충돌.')
        if isinstance(anchor_error,AnchorEvidenceConflict):
            if not anchor_error.evidence or any(not any(abs((a+b)/2-y)<=6 for _,(a,b) in groups)
                                                for y in anchor_error.evidence):
                review_errors.append('독립 날짜/원금 행의 미확정 추가 후보.')
        hint=cancellation_hint(page)
        cancellation={'detected':hint,'rows':[],'verified':not hint,
                      'reason':'취소접수 별도 행 경계 확인 필요' if hint else None}
    elif candidate is not None:
        anchored=candidate
        full,box,a,b,groups,slope=(anchored[k] for k in ('full','box','a','b','groups','slope'))
        separators={};physical_separator_verified=False
        cancellation=discover_cancel(anchored)
    else:
        raise ValueError('삼성 상세표와 독립 물리행 경계를 확인하지 못했습니다.') from (anchor_error or legacy_error)
    witness=[]
    crops=[]; dest=[]; meta={}; rows=[]; scale=im.shape[1]/1040
    def blank_optical_candidate(bbox,key):
        # Inverse-shear exact crop on unmodified source pixels. No thresholded
        # component removal, no extrapolation or neighboring cell pixels.
        left,y0,right,y1=bbox
        xx,yy=np.meshgrid(np.arange(max(0,left),min(im.shape[1],right)),
                          np.arange(max(0,int(min(y0+slope*left,y0+slope*right))-2),min(im.shape[0],int(max(y1+slope*left,y1+slope*right))+3)))
        if not xx.size:return False
        m=(yy-slope*xx>=y0)&(yy-slope*xx<y1)
        raw=im[yy[m],xx[m]]
        if raw.size<100:return False
        if key=='date':
            if int(raw.min())<252 or int(raw.max())-int(raw.min())>3:return False
        else:
            # The rectified row boundaries are independently validated dotted rules.
            # Allow only very faint JPEG ringing in their 3px edge strip.
            ry=yy[m]-slope*xx[m]-y0
            edge=(ry<3)|(ry>=(y1-y0-3))
            if np.any(raw[~edge]<245) or np.any(raw[edge]<230):return False
        for t in page.get('tokens',[]):
            tx,ty,ex,ey=t['box']
            # Whole OCR overlap, not just token center.
            if ex<=left or tx>=right:continue
            t0=min(ty-slope*tx,ty-slope*ex);t1=max(ey-slope*tx,ey-slope*ex)
            overlap=max(0,min(t1,y1)-max(t0,y0))
            # Adjacent row OCR bounding boxes may overhang white space. Reject
            # center within row or substantial overlap; exact blank pixels remain mandatory.
            if y0<=(t0+t1)/2<y1 or overlap>min(2.0,.05*(t1-t0)):return False
        return True

    def add(obj,key,bbox,numeric=False):
        left,y0,right,y1=bbox; cell=full[y0:y1,left:right].copy()
        if not cell.size:raise ValueError('삼성 상세표 칸이 잘렸습니다.')
        # A blank-date candidate only; ordinary missing dates remain blocked.
        if ((key in ('date','principal','fee','balance','benefit_amount','points','benefit','installment','sale') and obj.get('group') in ('normal','inst')) or (key in ('fee','balance','points') and obj.get('group','').endswith('total'))) and blank_optical_candidate(bbox,key):
            obj[key]={'text':'','score':0,'ink':False,'_blank_candidate':True,'_blank_key':key}
            crops.append(cv2.cvtColor(cell,cv2.COLOR_GRAY2BGR));dest.append(obj[key])
            return
        if anchored is not None:
            # Alternate layout uses a raw ink envelope. Never drop tiny,
            # detached minus signs or neighboring digit fragments by area.
            ys,xs=np.where(cell<245)
            if not len(xs):return
            # Isolated JPEG ringing at the border is not a clipped
            # glyph. Keep its pixels in OCR, but veto a coherent connected
            # stroke touching either edge (including a detached minus).
            _,_,stats,_=cv2.connectedComponentsWithStats((cell<245).astype('uint8'),8)
            source_boundary=any((x==0 or x+w==cell.shape[1]) and
                                a>=max(3,round(.8*scale*scale)) and
                                max(w,h)>=max(3,round(2*scale)) and
                                not printed_horizontal_rule(full,(left,y0,right,y1),y,h)
                                for x,y,w,h,a in stats[1:])
            pad=max(2,round(scale))
            xlo=max(0,int(xs.min())-pad);xhi=min(cell.shape[1],int(xs.max())+pad+1)
            ylo=max(0,int(ys.min())-pad);yhi=min(cell.shape[0],int(ys.max())+pad+1)
            v=cell[ylo:yhi,xlo:xhi].copy()
            v=cv2.copyMakeBorder(v,2,2,4,4,cv2.BORDER_CONSTANT,value=255)
            obj[key]={'text':'','score':0,'ink':True,'edge_ink':source_boundary}
            whole=[]
            for t in page.get('tokens',[]):
                x0,by0,x1,by1=t['box'];cx2=(x0+x1)*.5;cy2=(by0+by1)*.5-slope*cx2
                if y0<=cy2<=y1 and left<=cx2<right:
                    if left-3*scale<=x0 and x1<=right+3*scale and by1-by0<=2*(y1-y0):whole.append(t)
                    # OCR word-box overhang is not itself raw ink.
                    # A genuinely clipped source stroke is vetoed above.
            if len(whole)==1:obj[key]['alt']={'text':whole[0]['text'],'score':whole[0].get('score',0)}
            crops.append(cv2.cvtColor(v,cv2.COLOR_GRAY2BGR));dest.append(obj[key])
            return
        # Remove only narrow column rules flush with crop edges.
        mask=(cell<180).astype('uint8'); cy,cx=cell.shape
        for j in range(cx):
            if (j<2.7*scale or j>cx-1-2.7*scale) and mask[:,j].mean()>.89: mask[:,j]=0;cell[:,j]=255
        # Connected components eliminate single scan speckles. Dots/grouping commas retained near text.
        n,labels,stats,cen=cv2.connectedComponentsWithStats(mask)
        good=[i for i in range(1,n) if stats[i,cv2.CC_STAT_AREA]>=max(2,round(scale*scale*.65)) and (stats[i,cv2.CC_STAT_HEIGHT]>4*scale or stats[i,cv2.CC_STAT_AREA]>8*scale*scale)]
        if not good:return
        if not any(stats[i,cv2.CC_STAT_HEIGHT]>5.2*scale for i in good):return
        xlo=int(min(stats[i,cv2.CC_STAT_LEFT] for i in good));xhi=int(max(stats[i,cv2.CC_STAT_LEFT]+stats[i,cv2.CC_STAT_WIDTH] for i in good))
        ylo=int(min(stats[i,cv2.CC_STAT_TOP] for i in good));yhi=int(max(stats[i,cv2.CC_STAT_TOP]+stats[i,cv2.CC_STAT_HEIGHT] for i in good))
        xlo=max(0,xlo-int(3*scale));xhi=min(cx,xhi+int(3*scale));ylo=max(0,ylo-int(scale));yhi=min(cy,yhi+int(scale))
        v=cell[ylo:yhi,xlo:xhi]; v=cv2.resize(v,(max(2,round(v.shape[1]*1.50)),v.shape[0]),interpolation=cv2.INTER_CUBIC)
        v=cv2.copyMakeBorder(v,2,2,4,4,cv2.BORDER_CONSTANT,value=255)
        obj[key]={'text':'','score':0,'ink':True}
        # The full-page detector provides a second uncropped observation only when its box
        # sits within this row/column. Never split digits of a token spanning multiple cells.
        whole=[]
        for t in page.get('tokens',[]):
            x0,by0,x1,by1=t['box'];cx2=(x0+x1)*.5; cy2=(by0+by1)*.5-slope*cx2
            if left-3*scale<=x0 and x1<=right+3*scale and y0<=cy2<=y1 and by1-by0<=2.0*(y1-y0):whole.append((x0,t))
        if len(whole)==1:obj[key]['alt']={'text':whole[0][1]['text'],'score':whole[0][1].get('score',0)}
        crops.append(cv2.cvtColor(v,cv2.COLOR_GRAY2BGR));dest.append(obj[key])
    add(meta,'period',box(a-19,a-1,.326,.644))
    add(meta,'header1',box(a+2,b-1,0,.523))
    add(meta,'header2',box(a+2,b-1,.529,.751))
    for group,(y0,y1) in groups:
        row={'group':group};rows.append(row)
        if group in ('normal','inst'):
            rid=f'{group}:{y0:.3f}:{y1:.3f}'
            row['physical_row_id']=rid
            witness.append({'physical_row_id':rid,'group':group})
        for key,x0,x1 in COLS:
            if group.endswith('total') and key not in ('merchant','principal','fee','balance','points'):continue
            add(row,key,box(y0+1.6,y1-1.2,x0,x1))
    adjustment_rows=[];adjustment_witness=[]
    if anchored is not None and cancellation['verified']:
        for v in cancellation['rows']:
            row={'group':'cancel','physical_row_id':v['row_id']}
            adjustment_rows.append(row);adjustment_witness.append(v['row_id'])
            for key,x0,x1 in [('date',0,.115),('card',.115,.25),('merchant',.25,.70),('product',.70,.83),('process_amount',.83,1)]:
                bbox=(round((v['left']+x0*v['span'])*scale),round((v['y0']+1)*scale),
                      round((v['left']+x1*v['span'])*scale),round((v['y1']-1)*scale))
                add(row,key,bbox)
    for i in range(0,len(crops),32):
        for dst,(sx,sc) in zip(dest[i:i+32],recognize_crops(engine,crops[i:i+32])):
            dst.update(text=sx.strip(), score=sc)
            if dst.pop('_blank_candidate',False):
                key=dst.pop('_blank_key',None)
                if not sx.strip():
                    dst.update(optical_blank_verified=True)
                    if key=='date':dst.update(blank_verified=True,blank_evidence='explicit_ancillary_section_visible_blank')
    result={'meta':meta,'rows':rows,'physical_row_witness':witness,'physical_separator_verified':physical_separator_verified,'separator_diagnostic':separators}
    if anchored is not None:
        diag=anchored['diagnostics']
        result.update(layout_mode='anchored_rows',section_order=anchored['sections'],
                      merged_header_recrop_verified=header_recovered,
                      physical_anchor_verified=not diag['anchor_ambiguous'],anchor_diagnostic=diag,
                      cancel_detected=cancellation['detected'],cancel_verified=cancellation['verified'],
                      cancel_reason=cancellation.get('reason'),adjustment_rows=adjustment_rows,
                      adjustment_witness=adjustment_witness)
    elif cancellation['detected']:
        result.update(cancel_detected=True,cancel_verified=False,cancel_reason=cancellation['reason'])
    if review_errors:result['layout_review_errors']=review_errors
    return result
