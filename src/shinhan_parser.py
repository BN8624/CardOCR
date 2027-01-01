"""Shinhan monthly itemized purchases layout with installment and FX subsections."""
import re
from card_table import *
from shinhan_merchant import collect as collect_merchant,resolve as resolve_merchants

def short_date(s):
    s=tight(s)
    m=re.fullmatch(r'(20\d\d|\d\d)[./-](\d{1,2})[./-](\d{1,2})\.?',s)
    if m:return iso(('20'+m[1] if len(m[1])==2 else m[1]),m[2],m[3])
    return None

def _review_mmdd_candidate(cell):
    """Two complete, calendar-valid component readings; review text only.

    A single comma/colon may be a misread printed separator. Never repair
    missing digits, join split numbers, infer a year, or use this as a date.
    """
    import math
    from datetime import date
    def components(raw):
        # Preserve ASCII digits and exact component boundaries. In particular
        # reject O/0 repairs, doubled separators and internal whitespace.
        import unicodedata
        if not isinstance(raw,str) or any(unicodedata.category(ch).startswith('C') for ch in raw):return None
        t=raw.strip()
        m=re.fullmatch(r'(?:(20[0-9]{2}|[0-9]{2})[./,:-])?([0-9]{1,2})[./,:-]([0-9]{1,2})',t)
        if not m:return None
        y,mo,d=m.groups();mo,d=int(mo),int(d)
        year=int(y)+2000 if y and len(y)==2 else int(y) if y else None
        try:date(year if year is not None else 2000,mo,d)
        except ValueError:return None
        return year,mo,d
    a,qa,b,qb=cell
    if not all(type(q) in (float,int) and math.isfinite(q) and .90<=q<=1 for q in (qa,qb)):return None
    u,v=components(a),components(b)
    if u is None or u!=v:return None
    return f'{u[1]:02}/{u[2]:02}'


def _count(s):
    m=re.fullmatch(r'([0-9,]+)건',tight(s));return amount(m[1]) if m else None

def _inst(s):
    m=re.fullmatch(r'(\d{1,2})[/／](\d{1,2})',tight(s))
    if m and 1<=int(m[2])<=int(m[1])<=60:return f'{int(m[1])}/{int(m[2])}'
    return None

def labelled_purchase_state(ts):
    """Exactly one printed 일시불/할부 interval on one physical line."""
    from datetime import date
    candidates=set()
    label=r'일시불(?:[/·ㆍ]|및)?할부'
    d=r'(?:20\d{2})[.년/\-]+\d{1,2}[.월/\-]+\d{1,2}(?:일|\.)?'
    pattern=re.compile(label+r'(?:이용기간|기간)?[:：]?'+'('+d+r')[~～〜]('+d+')')
    top=[z for z in ts if z['y']<.07]
    for y in cluster([z['y'] for z in top],.005):
        zz=nearby(top,y,.005)
        chunks=[];line=''
        for z in sorted(zz,key=lambda v:v['x']):
            token=tight(z['t']);chunks.append((len(line),len(line)+len(token),z['s']));line+=token
        for m in pattern.finditer(line):
            score=[v for begin,end,v in chunks if begin<m.end() and end>m.start()]
            if not score or min(score)<.73:continue
            ds=dates(m.group(1))+dates(m.group(2))
            if len(ds)!=2:continue
            a,b=iso(*ds[0]),iso(*ds[1])
            if not a or not b or a>b or (date.fromisoformat(b)-date.fromisoformat(a)).days>62:continue
            candidates.add((a,b))
    return (next(iter(candidates)) if len(candidates)==1 else None, len(candidates)>1)

def labelled_purchase_window(ts):
    return labelled_purchase_state(ts)[0]

def _window(ts):
    line=tjoin(z for z in ts if z['y']<.07)
    years=dates(line) or dates(tight(line))
    if len(years)<2:return None
    a,b=iso(*years[0]),iso(*years[1])
    if not a or not b or a>b:return None
    from datetime import date
    if (date.fromisoformat(b)-date.fromisoformat(a)).days>62:return None
    return a,b

def _month(ts,total_y):
    line=tjoin(z for z in ts if z['y']<.07)
    years=dates(line)
    if not years:years=dates(tight(line))
    if len(years)<2:return None
    try:
        # Product window is labelled 일시불/할부, not 단기카드대출.
        first,second=years[:2]; a,b=iso(*first),iso(*second)
        if not a or not b or a>b:return None
        footer=tight(tjoin(z for z in ts if total_y<z['y']<total_y+.08))
        cutoff=re.search(r'당사[에예]?(\d{1,2})월\d{1,2}일',footer)
        if cutoff and int(cutoff[1])==int(second[1]):return b[:7]
        explicit=re.search(r'(20\d\d)년(\d{1,2})월(?:분|명세|청구)',tight(line))
        if explicit:return f'{int(explicit[1]):04d}-{int(explicit[2]):02d}'
    except ValueError:pass
    return None

def _header_month_evidence(ts):
    """Keep absent month metadata distinct from malformed or conflicting claims."""
    stated=set();payments=set();payment_months=set();stated_partial=set();payment_partial=set();bad_statement=False;bad_payment=False
    top=[z for z in ts if z['y']<.12]
    prefix=r'(?:청구연월|청구년월|청구월|명세연월|명세년월|명세월|이용대금명세서|명세서)'
    suffix=r'(?:이용대금명세서|명세서|청구분|청구연월|청구년월|청구월|명세연월|명세년월|명세월)'
    statement_field=r'(?:청구연월|청구년월|청구월|명세연월|명세년월|명세월)'
    payment_field=r'(?:결제연월|결제년월|결제월|납부연월|납부년월|납부월)'
    # Month OCR may contain a visibly wrong digit/letter. Do not parse a
    # shorter numeric prefix ("1" from "1O", "05" from "051") as a month.
    raw_month=r'(\d{4})(?:년|[./-])([0-9A-Za-z?]+)(?:월)?'
    prefix_month=re.compile(prefix+r'[:：]?'+raw_month)
    suffix_month=re.compile(raw_month+r'(?:분)?'+suffix)
    payment_prefix=re.compile(payment_field+r'[:：]?'+raw_month)
    payment_suffix=re.compile(raw_month+r'(?:분)?'+payment_field)
    full_date=r'(20\d{2})[.년/\-]+(\d{1,2})[.월/\-]+(\d{1,2})(?:일|\.)?(?!\d)'
    payment_date_field=r'(?:결제예정일|결제일|납부일|자동이체일)'
    payment_pattern=re.compile(payment_date_field+r'[:：]?'+full_date)
    payment_date_month_claim=re.compile(payment_date_field+r'[:：]?'+raw_month)
    # Explicit full-date values labelled as a month are malformed in either
    # label order, even when the date itself is a valid date.
    raw_day=r'\d{4}[년./-][0-9A-Za-z?]+[월./-][0-9A-Za-z?]+(?:일|\.)?(?:분)?'
    statement_day_prefix=re.compile(prefix+r'[:：]?'+full_date)
    statement_day_suffix=re.compile(raw_day+suffix)
    payment_day_prefix=re.compile(payment_field+r'[:：]?'+full_date)
    payment_day_suffix=re.compile(raw_day+payment_field)
    other_role=re.compile(r'(?:결제예정일|결제일|납부일|자동이체일|이용기간|결제연월|결제년월|결제월|납부연월|납부년월|납부월)[:：]?$|[~～〜]$')
    statement_role=re.compile(statement_field+r'[:：]?$')
    date_tail=re.compile(r'^(?:[./-][0-9A-Za-z?]+|[0-9A-Za-z?]+일)')
    for y in cluster([z['y'] for z in top],.005):
        zz=nearby(top,y,.005);line='';chunks=[]
        for z in sorted(zz,key=lambda q:q['x']):
            token=tight(z['t']);chunks.append((len(line),len(line)+len(token),z['s']));line+=token
        def reliable(m):
            scores=[q for a,b,q in chunks if a<m.end() and b>m.start()]
            return bool(scores and all(.73<=q<=1 for q in scores))
        def eligible_suffix(m):
            # Do not borrow the value of a preceding labelled date/role.
            before=line[:m.start()]
            return not other_role.search(before) and not statement_role.search(before)
        def explicit_claims(field,pref,suff,partial):
            # A generic title (명세서) is allowed without a date. An explicit
            # month field with a delimiter or value-like text is not absence.
            # Check claims that the year+month regex could not even parse,
            # e.g. 명세월:XX or 청구월:. Keep the same confidence requirement.
            prefix_hits={m.start() for m in pref.finditer(line)}
            suffix_hits={m.end() for m in suff.finditer(line) if eligible_suffix(m)}
            claim=re.compile(field+r'([:：])?([0-9A-Za-z?./년월일-]+)?')
            for m in claim.finditer(line):
                colon,value=m.groups()
                label_end=m.end()-len(colon or '')-len(value or '')
                if m.start() in prefix_hits:continue
                if not colon and label_end in suffix_hits:continue
                if (colon or value) and reliable(m):
                    # A legible month without a year is partial, not false.
                    # Never invent a year; retain the month number only to
                    # detect conflicting explicitly printed claims.
                    v=re.fullmatch(r'(\d{1,2})(?:월)?',value or '')
                    if v and 1<=int(v[1])<=12:partial.add(int(v[1]))
                    else:return True
            return False
        if (any(reliable(m) for m in statement_day_prefix.finditer(line))
            or any(reliable(m) and eligible_suffix(m) for m in statement_day_suffix.finditer(line))
            or explicit_claims(statement_field,prefix_month,suffix_month,stated_partial)):
            bad_statement=True
        if (any(reliable(m) for m in payment_day_prefix.finditer(line))
            or any(reliable(m) and eligible_suffix(m) for m in payment_day_suffix.finditer(line))
            or explicit_claims(payment_field,payment_prefix,payment_suffix,payment_partial)):
            bad_payment=True
        # Payment months remain distinct from the statement month. They must
        # agree with each other and with a full printed payment date, if any.
        for pattern,values,is_payment,is_prefix in (
            (prefix_month,stated,False,True),(suffix_month,stated,False,False),
            (payment_prefix,payment_months,True,True),(payment_suffix,payment_months,True,False),
        ):
            for m in pattern.finditer(line):
                if not reliable(m) or (not is_prefix and not eligible_suffix(m)):continue
                yy,mo=m.groups()
                if (not re.fullmatch(r'\d{1,2}',mo) or not 1900<=int(yy)<=2100
                    or not 1<=int(mo)<=12
                    or (is_prefix and date_tail.match(line[m.end():]))):
                    if is_payment:bad_payment=True
                    else:bad_statement=True
                    continue
                values.add(f'{int(yy):04d}-{int(mo):02d}')
        # A printed payment date may omit its day/year. Do not guess either,
        # but never treat an explicit invalid year-month as absent evidence.
        for m in payment_date_month_claim.finditer(line):
            if reliable(m):
                yy,mo=m.groups()
                if not re.fullmatch(r'\d{1,2}',mo) or not 1900<=int(yy)<=2100 or not 1<=int(mo)<=12:
                    bad_payment=True
                else:payment_partial.add(int(mo))
        for m in payment_pattern.finditer(line):
            if reliable(m):
                d=iso(*m.groups())
                if d:payments.add(d);payment_months.add(d[:7])
                else:bad_payment=True
    bad_statement=bad_statement or len(stated_partial|{int(v[5:]) for v in stated})>1
    bad_payment=bad_payment or len(payment_partial|{int(v[5:]) for v in payment_months})>1
    return (next(iter(stated)) if len(stated)==1 and not bad_statement else None,
            next(iter(payment_months)) if len(payment_months)==1 and len(payments)<=1 and not bad_payment else None,
            bad_statement or bad_payment or len(stated)>1 or len(payments)>1 or len(payment_months)>1)

def statement_month_evidence(ts,total_y,scope_month,period,period_conflict=False):
    """Preserve existing internal statement scope, never substitute another date role.

    A receipt cutoff corroborates a usage window, not a printed payment date.
    """
    printed,payment,conflict=_header_month_evidence(ts)
    usage=period[1][:7] if period else None
    footer=tight(tjoin(z for z in ts if total_y<z['y']<total_y+.08))
    cutoff=re.search(r'당사[에예]?(\d{1,2})월\d{1,2}일',footer)
    cutoff_verified=bool(cutoff and period and '접수' in footer and '전표' in footer
                         and int(cutoff[1])==int(period[1][5:7]))
    if printed and scope_month and printed!=scope_month and not (cutoff_verified and usage==scope_month):conflict=True
    if period_conflict:conflict=True
    basis=None
    if scope_month and not conflict:
        if printed==scope_month:basis='printed_statement'
        elif usage==scope_month and cutoff_verified:basis='usage_period_end'
    return dict(statement_month_basis=basis,printed_statement_month=printed,
                payment_month=payment,usage_period_end_month=usage),conflict

def _bound_original_render(tab):
    """Bind a reloaded unaltered render to the actual Table transformation."""
    import math
    angle=getattr(tab,'deskew_angle',0)
    if not angle or not math.isfinite(angle) or abs(angle)>1.25:return None
    if not hasattr(tab,'_sh_original_render'):
        tab._sh_original_render=None
        source=getattr(tab,'_sh_source_image_path',None)
        cv,np=getattr(tab,'cv',None),getattr(tab,'np',None)
        if not source or cv is None or np is None:return None
        try:
            raw=cv.imdecode(np.fromfile(source,dtype=np.uint8),cv.IMREAD_GRAYSCALE)
            if raw is None or raw.shape!=tab.img.shape:return None
            mat=cv.getRotationMatrix2D((tab.w/2,tab.h/2),angle,1.)
            # Bind the unaltered image to the exact raster used by this Table;
            # no externally supplied transform, guessed angle or stale image.
            check=cv.warpAffine(raw,mat,(tab.w,tab.h),flags=cv.INTER_LINEAR,borderValue=255)
            if not np.array_equal(check,tab.img):return None
            tab._sh_original_render=(raw,cv.invertAffineTransform(mat))
        except (OSError,ValueError,TypeError,cv.error):return None
    return tab._sh_original_render


def _unaltered_roi(tab,y,col,dy):
    """Read original raw pixels; when deskewed, inverse-map conservatively."""
    import math
    a,b=col;angle=getattr(tab,'deskew_angle',0)
    if not angle:
        return tab.img[max(0,int((y-dy)*tab.h)):min(tab.h,int((y+dy)*tab.h)),max(0,int(a*tab.w)):min(tab.w,int(b*tab.w))]
    bound=_bound_original_render(tab)
    if bound is None:return None
    raw,inv=bound
    corners=tab.np.array([[a*tab.w,(y-dy)*tab.h,1],[b*tab.w,(y-dy)*tab.h,1],
                         [a*tab.w,(y+dy)*tab.h,1],[b*tab.w,(y+dy)*tab.h,1]])@inv.T
    # The bounding rectangle includes all source points, with one extra pixel
    # for interpolation; any unexpected ink is a veto, never trimmed away.
    x0=int(math.floor(corners[:,0].min()))-1;x1=int(math.ceil(corners[:,0].max()))+1
    y0=int(math.floor(corners[:,1].min()))-1;y1=int(math.ceil(corners[:,1].max()))+1
    if not (0<=x0<x1<=tab.w and 0<=y0<y1<=tab.h):return None
    return raw[y0:y1,x0:x1]

def raw_blank(tab, y, col, dy=.0065):
    if source_val(tab.ts,y,*col,dy)[0] or clipped_token_overlap(tab.ts,y,*col,dy):return False
    if tab.img is None:return True # synthetic tokens only
    patch=_unaltered_roi(tab,y,col,dy)
    return bool(patch is not None and patch.size and int(patch.min())>=240 and int(patch.max())-int(patch.min())<=15)


def _verified_raw_cell_blank(tab,y,col,cell,dy=.0065):
    return bool(tab.img is not None and not cell[0] and not cell[2] and raw_blank(tab,y,col,dy))


def _strict_printed_fee_blank(tab,y,col,cell,dy=.0065):
    """Extra blank proof only for the newly supported printed-original fee."""
    if not _verified_raw_cell_blank(tab,y,col,cell,dy):return False
    # Even a token that crosses the cell boundary is counterevidence. The
    # normal column assignment may reject it, but that cannot prove absence.
    lo,hi=col
    for z in tab.ts:
        if not z.get('t'):continue
        x,cy=z['x'],z['y']
        hw=max(0.,(z.get('x1',x)-z.get('x0',x))/2)
        hh=max(0.,(z.get('y1',cy)-z.get('y0',cy))/2)
        if x+hw>lo and x-hw<hi and cy+hh>y-dy and cy-hh<y+dy:return False
    # A production Table only has pixels when it loaded the OCR render. Bind
    # an undeskewed render to that path too; the rotated branch already uses
    # the verified original/affine binding in _unaltered_roi.
    source=getattr(tab,'_sh_source_image_path',None)
    if source and not getattr(tab,'deskew_angle',0):
        if not hasattr(tab,'_sh_raw_matches_source'):
            tab._sh_raw_matches_source=False
            cv,np=getattr(tab,'cv',None),getattr(tab,'np',None)
            if cv is None or np is None:return False
            try:
                raw=cv.imdecode(np.fromfile(source,dtype=np.uint8),cv.IMREAD_GRAYSCALE)
                tab._sh_raw_matches_source=bool(raw is not None and np.array_equal(raw,tab.img))
            except (OSError,ValueError,TypeError,cv.error):return False
        if not tab._sh_raw_matches_source:return False
    roi=_unaltered_roi(tab,y,col,dy)
    return bool(roi is not None and roi.size and int(roi.min())>=250 and int(roi.max())-int(roi.min())<=5)

def native_date_blank_verified(doc,p,tab,y,col,dy=.0065):
    """Use exact native PDF raster only; no deskew transform or uncertain source."""
    if not raw_blank(tab,y,col) or tab.img is None or getattr(tab,'deskew_angle',None)!=0:return False
    source=doc.get('_source_pdf_bytes') or doc.get('_source_pdf')
    if not source:return False
    try:
        from pathlib import Path
        import pypdfium2 as pdf
        from math import ceil
        from scan_geometry import verify_native_blank_roi
        with pdf.PdfDocument(source if isinstance(source,bytes) else Path(source)) as source_doc:
            if len(source_doc)!=len(doc.get('pages',[])) or not 1<=p['page']<=len(source_doc):return False
            page=source_doc[p['page']-1]
            try:
                dpi=doc.get('dpi')
                if not isinstance(dpi,(int,float)) or dpi<=0:return False
                w,h=page.get_size()
                # This app's OCR emits a full-page PDFium render at doc.dpi.
                # Any mismatch (rotation/crop/deskew/size) is not suitable.
                if page.get_rotation()!=0 or (p.get('width'),p.get('height'))!=(tab.w,tab.h):return False
                if (ceil(w*dpi/72),ceil(h*dpi/72))!=(tab.w,tab.h):return False
                a,b=col
                g={'rotation':0,'deskew_degrees':0,'crop':(0,0,0,0),'page_bbox':page.get_bbox()}
                return verify_native_blank_roi(page,(a,max(0,y-dy),b,min(1,y+dy)),g)
            finally:page.close()
    except Exception:return False

_MAJOR_TOTALS={'일시불합계','할부합계','연회비합계'}
_NESTED_TOTALS={'일시불(생활형정기결제)소계','일시불(일반)소계'}
_FEE_LABELS=lambda name: name=='기본연회비' or name.startswith('서비스연회비')


def _pair_matches(cell,norm):
    """Two nonempty, finite, independent OCR readings of the same value."""
    import math
    if not cell[0] or not cell[2]:return False
    if not all(math.isfinite(q) and .73<=q<=1 for q in (cell[1],cell[3])):return False
    a,b=norm(cell[0]),norm(cell[2])
    return a is not None and a!='' and a==b


def _recover_joined_merchant(tab,y,cols,row,neighbors,dy=.0065):
    """Restore only the merchant part of one complete card/merchant page token.

    The card crop independently constrains the prefix; the merchant crop
    independently confirms the entire suffix. Never alter the card evidence.
    """
    import math
    def confident(score):
        return type(score) in (int,float) and math.isfinite(score) and .73<=score<=1
    if getattr(tab,'img',None) is None:return None
    merchant,card=row['merchant'],row['card']
    if merchant[0] or not merchant[2] or not confident(merchant[3]):return None
    alias=tight(card[2])
    alias_pattern=r'(?:본인|가족|법인)[0-9*]{1,5}'
    if not re.fullmatch(alias_pattern,alias) or not confident(card[3]):return None
    if card[0] and not _pair_matches(card,tight):return None
    target=tight(merchant[2])
    if not target or re.match(r'[0-9*]',target):return None
    clo,chi=cols['card'];mlo,mhi=cols['merchant']
    if not (0<=clo<chi<=mlo<mhi<=1 and 0<=y-dy<y+dy<=1):return None
    # A crop may extend into the margins of a neighboring row. Bind
    # the complete page box by its center to the independent row positions,
    # then reject any ambiguity in actual box/row ownership.
    positions=sorted(set(neighbors))
    if y not in positions:return None
    if any(other!=y and abs(other-y)<=dy for other in positions):return None
    tokens=[z for z in tab.ts if z['x0']<mhi and z['x1']>clo
            and z['y0']<y+dy and z['y1']>y-dy]
    def owner(z):
        distances=sorted((abs(z['y']-v),v) for v in positions)
        if len(distances)>1 and distances[0][0]>=distances[1][0]:return None
        return distances[0][1]
    if any(not token_on_canvas(z) or owner(z) is None for z in tokens):return None
    owned=[z for z in tokens if owner(z)==y and abs(z['y']-y)<dy]
    if len(owned)!=1:return None
    z=owned[0]
    if not confident(z['s']):return None
    if not (clo<=z['x0']<chi and mlo<z['x1']<=mhi and
            z['y0']<=y<=z['y1'] and
            abs(z['y']-(z['y0']+z['y1'])/2)<1e-9):return None
    if any(v!=y and z['y0']<=v<=z['y1'] for v in positions):return None
    # Do not ignore a second box touching this physical row, or
    # overlapping the actual joined box, even if its center is elsewhere.
    for other in tokens:
        if other is z:continue
        if other['y0']<=y<=other['y1']:return None
        if (other['x0']<z['x1'] and other['x1']>z['x0'] and
                other['y0']<z['y1'] and other['y1']>z['y0']):return None
    # Preserve the page reading's suffix, with only existing whitespace
    # normalization in the comparison. The alias may omit one ASCII
    # digit or mask glyph, but cannot substitute a role or digit.
    token=clean(z['t'])
    match=re.fullmatch(r'((?:본인|가족|법인)(?:\s*[0-9*]){1,5})\s*([^0-9*\s].*)',token)
    if not match:return None
    prefix,suffix=tight(match[1]),clean(match[2])
    if not re.fullmatch(alias_pattern,prefix) or tight(suffix)!=target:return None
    allowed={alias}
    allowed.update(alias[:i]+alias[i+1:] for i in range(2,len(alias)))
    if prefix not in allowed:return None
    return [suffix,z['s'],merchant[2],merchant[3]]


def _faint_ink(tab):
    # The global Otsu mask can miss light-grey printed subtotal headings or
    # an actual zero in the principal lane. Add a second conservative mask,
    # never change the raw grayscale used to certify genuine blank cells.
    if getattr(tab,'img',None) is None or getattr(tab,'cv',None) is None:return None
    if not hasattr(tab,'_sh_faint_ink'):
        tab._sh_faint_ink=tab.np.maximum(tab.ink,(tab.img<205).astype('uint8')*255)
    return tab._sh_faint_ink


def _centers(tab,col,y0,y1,dy=.0058):
    usual=tab.centers(*col,y0,y1,dy)
    mask=_faint_ink(tab)
    if mask is None:return usual
    old=tab.ink;tab.ink=mask
    try:more=tab.centers(*col,y0,y1,dy)
    finally:tab.ink=old
    # Keep all original bands. Add independent faint positions; if a band
    # splits/merges ambiguously, keep the alternatives for the witness veto.
    extra=[v for v in more if not any(abs(v-u)<=.0045 for u in usual)]
    for u in usual:
        matches=[v for v in more if abs(v-u)<=.0045]
        if len(matches)>1:
            extra.extend(v for v in matches if v not in extra and abs(v-u)>.0005)
    return sorted(usual+extra)



def _orientation_profile(tab):
    from shinhan_row_witness import physical_bands
    ts=tab.ts
    heads=[z for z in ts if z['y']<.28 and '이용일자' in tight(z['t']) and z['x']<.22]
    total=[z for z in ts if tight(z['t']) in ('총합계','총합게','총합겨','총합') and .10<z['x']<.35]
    if len(heads)!=1 or len(total)!=1:return None
    y0=heads[0]['y']+.012;y1=total[0]['y']-.008;dx=heads[0]['x0']-.060
    if y1<=y0 or abs(dx)>.045:return None
    lanes={'date':(.047,.112),'principal':(.469,.54),'merchant':(.166,.344)}
    events={k:_centers(tab,(a+dx,b+dx),y0,y1) for k,(a,b) in lanes.items()}
    phys,amb=physical_bands(events)
    aligned=sum(sum(abs(d-v)<=.0045 for v in events['principal'])==1
                and any(abs(d-v)<=.0045 for v in events['merchant']) for d in events['date'])
    return len(phys),len(amb),len(events['date']),aligned


def _prefer_unwarped_table(tab,p):
    # The page-wide deskew estimate can accidentally make a dense table less
    # aligned. Only revert to the exact original raster and original tokens
    # if independent raw lane geometry strictly reduces ambiguity WITHOUT
    # losing a physical or dated band/its alignment. Never optimize for a
    # printed total, a recognized amount, or a desired transaction count.
    bound=_bound_original_render(tab)
    if bound is None:return tab
    from copy import copy
    raw=copy(tab);raw.img=bound[0];raw.ts=page_tokens(p);raw.deskew_angle=0.
    _,raw.ink=raw.cv.threshold(raw.img,0,255,raw.cv.THRESH_BINARY_INV|raw.cv.THRESH_OTSU)
    raw.__dict__.pop('_sh_faint_ink',None)
    raw_profile=_orientation_profile(raw);profile=_orientation_profile(tab)
    if not raw_profile or not profile:return tab
    phys,amb,date_n,aligned=raw_profile;old_phys,old_amb,old_date,old_aligned=profile
    if phys and date_n and phys>=old_phys and amb<old_amb and date_n==old_date and aligned==date_n and aligned>=old_aligned:
        return raw
    return tab

def _faint_cells(tab,ys,cols,dy=.0065):
    mask=_faint_ink(tab)
    if mask is None:return tab.cells(ys,cols,dy)
    old=tab.ink;tab.ink=mask
    try:return tab.cells(ys,cols,dy)
    finally:tab.ink=old


def _recover_faint_missing(tab,ys,cols,cells,keys=('merchant','principal')):
    """Retry only absent crop reads in light-ink rows; never override a conflict."""
    if _faint_ink(tab) is None:return cells
    for y,row in zip(ys,cells):
        retry={k:cols[k] for k in keys if k in cols and k in row and row[k][0] and not row[k][2]}
        if not retry:continue
        reread=_faint_cells(tab,[y],retry)[0]
        for k,c in reread.items():
            norm=tight if k=='merchant' else won_amount
            if c[0]==row[k][0] and _pair_matches(c,norm):row[k]=c
    return cells


def _principal_retry_candidate(cell):
    """Allow a missing digit in malformed grouping, never a valid conflict."""
    import math
    first,second=cell[0],cell[2]
    if not first or not second or not all(math.isfinite(q) and 0<=q<=1 for q in (cell[1],cell[3])) or cell[3]<.73:
        return None
    v=won_amount(second)
    if v is None or _pair_matches(cell,won_amount):return None
    a=won_amount(first)
    if a is not None:return v if a==v else None
    # A primary groups digits incorrectly when a single glyph is missed.
    # Do not strip other characters/signs or repair a valid different number.
    t=tight(first)
    if not re.fullmatch(r'[0-9]{1,3}(?:,[0-9]{1,3})+',t) or v<=0:return None
    digits=t.replace(',',''); full=str(v)
    if len(full)!=len(digits)+1 or not any(full[:i]+full[i+1:]==digits for i in range(len(full))):return None
    return v


def _recover_principal_native(doc,p,tab,y,col,cell,neighbors,reader=None):
    """Only independent full source cells; no arithmetic inference.

    Exact 300dpi render binding, native re-render, all raw ink retained;
    an explicit numeric disagreement, edge ink or sign ambiguity vetoes.
    """
    candidate=_principal_retry_candidate(cell)
    if candidate is None or tab.img is None:return None
    angle=getattr(tab,'deskew_angle',0)
    bound=_bound_original_render(tab) if angle else None
    if angle and bound is None:return None
    original=bound[0] if bound else tab.img
    source=doc.get('_source_pdf_bytes') or doc.get('_source_pdf')
    if not source or doc.get('dpi')!=300:return None
    if any(abs(y-n)<=.013 for n in neighbors if n!=y):return None
    lo,hi=col;dy=.0065
    cv,np=tab.cv,tab.np
    try:
        import pypdfium2 as pdf
        if not hasattr(tab,'_sh_native_amount_image'):
            with pdf.PdfDocument(source) as pd:
                if len(pd)!=len(doc['pages']):return None
                pg=pd[p['page']-1]
                try:
                    if pg.get_rotation()!=0:return None
                    import math
                    pw,ph=pg.get_size()
                    if math.ceil(pw*600/72)*math.ceil(ph*600/72)>35_000_000:return None
                    bit=pg.render(scale=300/72)
                    try:base=np.asarray(bit.to_pil().convert('RGB')).copy()
                    finally:bit.close()
                    raw_path=getattr(tab,'_sh_source_image_path',None)
                    if not raw_path:return None
                    packed=np.fromfile(raw_path,dtype=np.uint8)
                    cached=cv.imdecode(packed,cv.IMREAD_COLOR)
                    gray=cv.imdecode(packed,cv.IMREAD_GRAYSCALE)
                    if cached is None or not np.array_equal(base,cv.cvtColor(cached,cv.COLOR_BGR2RGB)) or not np.array_equal(gray,original):return None
                    bit=pg.render(scale=600/72)
                    try:tab._sh_native_amount_image=cv.cvtColor(np.asarray(bit.to_pil().convert('RGB')),cv.COLOR_RGB2GRAY)
                    finally:bit.close()
                finally:pg.close()
        native=tab._sh_native_amount_image
        from hyundai_compact_money import sign_proof
        images=[]
        for im in (original,native):
            h,w=im.shape
            if bound:
                corners=np.array([[lo*tab.w,(y-dy)*tab.h,1],[hi*tab.w,(y-dy)*tab.h,1],
                                  [lo*tab.w,(y+dy)*tab.h,1],[hi*tab.w,(y+dy)*tab.h,1]])@bound[1].T
                c=int(np.floor(corners[:,0].min()*w/tab.w))-1;d=int(np.ceil(corners[:,0].max()*w/tab.w))+1
                a=int(np.floor(corners[:,1].min()*h/tab.h))-1;b=int(np.ceil(corners[:,1].max()*h/tab.h))+1
            else:a,b,c,d=int((y-dy)*h),int((y+dy)*h),int(lo*w),int(hi*w)
            if not (0<=a<b<=h and 0<=c<d<=w):return None
            raw=im[a:b,c:d]
            ink=raw<245
            if not ink.any() or any((ink[0].any(),ink[-1].any(),ink[:,0].any(),ink[:,-1].any())):return None
            if not sign_proof(raw,'-' if candidate<0 else '+'):return None
            yy,xx=np.where(ink)
            # No removal of marks; trim outer blank pixels only.
            crop=raw[yy.min():yy.max()+1,xx.min():xx.max()+1]
            if crop.shape[0]<4:return None
            for pad in (max(4,round(crop.shape[0]*.14)),max(6,round(crop.shape[0]*.20)),max(8,round(crop.shape[0]*.32))):
                view=cv.copyMakeBorder(crop,pad,pad,pad,pad,cv.BORDER_CONSTANT,value=255)
                images.append(cv.cvtColor(view,cv.COLOR_GRAY2BGR))
        if reader is None:
            import card_table
            from ocr_worker import recognize_crops
            if card_table._ocr is None:return None
            reads=recognize_crops(card_table._ocr,images)
        else:reads=reader(images)
        import math
        if len(reads)!=6:return None
        # Strong agreement from each distinct raster, and no valid competing read.
        if any(won_amount(t) is not None and won_amount(t)!=candidate and math.isfinite(q) and q>=.73 for t,q in reads):return None
        proof=[]
        for group in (reads[:3],reads[3:]):
            strong=[(t,q) for t,q in group if won_amount(t)==candidate and math.isfinite(q) and .9<=q<=1]
            if not strong:return None
            t,q=max(strong,key=lambda x:x[1]);proof.extend([t,float(q)])
        return proof
    except (OSError,ValueError,TypeError,IndexError,cv.error):return None


def _subtotal_source(tab,cols,y):
    label,score=source_val(tab.ts,y,*cols['merchant'],.0065)
    label=tight(label)
    if label not in _MAJOR_TOTALS|_NESTED_TOTALS or not .73<=score<=1:return None
    # A real dated/aliased/instalment/original-purchase row is never excluded
    # merely because its merchant resembles a subtotal title.
    if not all(raw_blank(tab,y,cols[k]) for k in ('date','card','orig','inst')):return None
    return label


def _proven_subtotals(tab,cols,positions):
    candidates={y:_subtotal_source(tab,cols,y) for y in positions}
    candidates={y:n for y,n in candidates.items() if n}
    if not candidates or tab.img is None:return candidates
    # Dual full-page/cell reading of the exact printed subtotal label. The
    # numeric subtotal is checked separately, even if its crop remains unread.
    names={};ys=sorted(candidates)
    reads=_faint_cells(tab,ys,{'merchant':cols['merchant']})
    for y,c in zip(ys,reads):
        if _pair_matches(c['merchant'],tight) and tight(c['merchant'][0])==candidates[y]:names[y]=candidates[y]
    return names



def _explicit_fee_review_label(name):
    # Recognize a fee field, not a subtotal or an unrelated undated merchant.
    # Additional explicit generic labels are review-only, never date proof.
    return bool((_FEE_LABELS(name) or name in ('연회비','카드연회비'))
                and not any(word in name for word in ('합계','소계','총계')))

def transaction_centers(tab,cols,y0,y1):
    dates=_centers(tab,cols['date'],y0,y1)
    ps=_centers(tab,cols['principal'],y0,y1)
    ms=_centers(tab,cols['merchant'],y0,y1)
    positions=[y for y in ps if not any(abs(y-d)<=.007 for d in dates)
               and any(abs(y-m)<=.0045 for m in ms)]
    subtotals=_proven_subtotals(tab,cols,positions)
    extra=[(y,tight(source_val(tab.ts,y,*cols['merchant'],.0065)[0])) for y in positions if y not in subtotals]
    # Store independently identified subtotal positions for the row witness;
    # do not suppress an orphan whose position does not match a proved title.
    tab._sh_subtotals=subtotals
    for y,label in sorted(subtotals.items()):
        if label!='연회비합계':continue
        before=[z for z,n in subtotals.items() if z<y and n in ('일시불합계','할부합계')]
        if not before:continue
        lo=max(before)
        if any(lo<z<y for z in subtotals):continue
        candidates=[(z,n) for z,n in extra if lo<z<y]
        if not candidates or not all(raw_blank(tab,z,cols['date']) for z,_ in candidates):continue
        if not all(_FEE_LABELS(n) for _,n in candidates):continue
        dates.extend(z for z,_ in candidates)
    # Row existence and date-policy approval are separate. A clearly labelled
    # fee on its own independent principal/merchant band may survive into a
    # review workbook even when surrounding pale subtotal proof failed. Never
    # synthesize an OCR-token-only row, repeat a dated/approved row, or hide an
    # ambiguous physical band. Unproven rows do not gain date eligibility.
    retained={}
    if tab.img is not None and getattr(tab,'cv',None) is not None and getattr(tab,'ink',None) is not None:
        for y,name in extra:
            if y in dates or not _explicit_fee_review_label(name):continue
            _,q=source_val(tab.ts,y,*cols['merchant'],.0065)
            if not .73<=q<=1:continue
            if sum(abs(y-v)<=.0045 for v in ps)!=1 or sum(abs(y-v)<=.0045 for v in ms)!=1:continue
            retained[y]=name
    tab._sh_retained_fee_rows=retained
    dates.extend(retained)
    # A missing date band must not hide a physical purchase. Only retain a
    # unique merchant/principal band with its own card alias, then force
    # review; never infer a missing date or treat it as an annual fee.
    undated=set()
    if tab.img is not None and getattr(tab,'cv',None) is not None:
        for y,name in extra:
            if y in dates or not name or any(abs(y-v)<=.013 for v in dates):continue
            # Subtotal-like undated bands (even with a card alias and
            # principal) are not transaction candidates. Keep their physical
            # witness unresolved; only the existing exact subtotal proof may
            # exclude a band from the independent inventory. Dated merchants
            # continue through the ordinary transaction path above.
            if re.search(r'(?:소계|합계|총계)$',name):continue
            if sum(abs(y-v)<=.0045 for v in ps)!=1 or sum(abs(y-v)<=.0045 for v in ms)!=1:continue
            alias,aq=source_val(tab.ts,y,*cols['card'],.0065)
            _,mq=source_val(tab.ts,y,*cols['merchant'],.0065)
            if not (.73<=aq<=1 and .73<=mq<=1 and re.fullmatch(r'(?:본인|가족|법인)[0-9*]{1,5}',tight(alias))):continue
            undated.add(y)
    tab._sh_undated_purchase_rows=undated
    dates.extend(undated)
    return sorted(dates),subtotals


def explicit_annual_fee(y,merchant,subtotals,tab,cols):
    preceding=[v for v in subtotals if v<y]
    following=[v for v in subtotals if v>y]
    return (bool(preceding and following) and subtotals[max(preceding)] in ('일시불합계','할부합계')
        and subtotals[min(following)]=='연회비합계' and _FEE_LABELS(tight(merchant))
        and all(raw_blank(tab,y,cols[k]) for k in ('date','card','inst')))


def independent_page_witness(tab,cols,y0,y1,ys):
    from shinhan_row_witness import physical_bands,match_positions,inventory_ids
    if tab.img is None:return None
    events={k:_centers(tab,cols[k],y0,y1) for k in ('date','principal','merchant')}
    phys,amb=physical_bands(events)
    # Only one proven subtotal can match a geometric band. Its exact source
    # title, dual reading, and raw blank lanes were established before value
    # aggregation; unresolved bands remain independent physical evidence.
    subtotals=getattr(tab,'_sh_subtotals',{})
    def is_printed_subtotal(y):
        return sum(abs(y-v)<=.0045 for v in subtotals)==1 and _subtotal_source(tab,cols,y) is not None
    # A duplicate/overlapping or one-lane band remains a veto even beside
    # a genuine subtotal. Do not turn uncertain geometry into a clean page.
    phys=[y for y in phys if any(abs(y-a)<=.0045 for a in amb) or not is_printed_subtotal(y)]
    report=match_positions(phys,ys)
    report['orphan_or_overlap']=len(amb)
    report['ok']=report['ok'] and not amb
    ids,linked=inventory_ids(tab.page_number,tab.h,phys,ys)
    if len(ids)!=len(set(ids)):
        report['ok']=False;report['duplicate_inventory_ids']=True
    report['inventory_verified']=bool(ids and not amb and len(ids)==len(set(ids)))
    return report,ids,linked

def parse(doc):
    r=start('SHINHAN','신한 이번달 내실 금액·총합계형')
    merchant_pages=[]
    for p in doc.get('pages',[]):
        pn=p['page'];label=f'{pn}쪽';tab=Table(p)
        tab._sh_source_image_path=p.get('image_path')
        tab=_prefer_unwarped_table(tab,p);ts=tab.ts
        page_check_start=len(r['checks'])
        heads=[z for z in ts if z['y']<.28 and ('이용일자' in tight(z['t']) ) and z['x']<.22]
        total=[z for z in ts if tight(z['t']).replace(' ','') in ('총합계','총합게','총합겨','총합') and .10<z['x']<.35]
        if len(heads)!=1 or len(total)!=1:
            error(r,label+' 거래 표머리/총합계 위치 미확인');continue
        head=heads[0];tot=total[0];y0=head['y']+.012;y1=tot['y']-.008
        if y1<=y0:error(r,label+' 거래영역 역전');continue
        dx=head['x0']-.060
        if abs(dx)>.045:error(r,label+' 지원하지 않는 열 배치');continue
        window=_window(ts)
        direct_period,period_conflict=labelled_purchase_state(ts)
        if direct_period and window and direct_period!=window:period_conflict=True;direct_period=None
        if period_conflict:error(r,label+' 일시불/할부 인쇄기간 상충')
        if not window:error(r,label+' 이용기간 범위 미확인')
        month=_month(ts,tot['y'])
        month_evidence,month_conflict=statement_month_evidence(ts,tot['y'],month,direct_period,period_conflict)
        # Compatibility path: a previously unresolved scope can be established
        # only by a unique explicit printed statement label corroborated by the
        # same page's independently labelled purchase window. Payment dates
        # alone never create the internal statement-month scope.
        if (month is None and not month_conflict and direct_period and window==direct_period
            and month_evidence['printed_statement_month']==direct_period[1][:7]):
            month=month_evidence['printed_statement_month']
            month_evidence,month_conflict=statement_month_evidence(ts,tot['y'],month,direct_period,period_conflict)
        if month_conflict:error(r,label+' 명세월 인쇄 근거 상충')
        if month is not None and not month_evidence['statement_month_basis']:error(r,label+' 명세월 출처 미확인')
        cols0={'date':(.047,.112),'card':(.113,.166),'merchant':(.166,.344),'orig':(.346,.408),
               'inst':(.412,.465),'principal':(.469,.54),'fee':(.543,.622),'benefit':(.625,.686),'adj':(.688,.754),'remaining':(.758,.835)}
        cols={k:(a+dx,b+dx) for k,(a,b) in cols0.items()}
        ys,subtotals=transaction_centers(tab,cols,y0,y1)
        tab.page_number=pn
        r.setdefault('physical_required_pages',[]).append(pn)
        proof=independent_page_witness(tab,cols,y0,y1,ys)
        linked=[None]*len(ys)
        if proof is not None:
            witness,ids,candidate_links=proof
            r.setdefault('physical_witness',[]).append({'page':pn,**witness})
            if witness['inventory_verified']:
                r.setdefault('physical_pages',[]).append({'page':pn,'row_ids':ids})
                linked=candidate_links
            if not witness['ok']:error(r,label+' 독립 물리행 위치와 추출행 1:1 불일치')
        else:error(r,label+' 독립 원본 물리행 증거를 확인하지 못했습니다.')
        row_positions=ys+[tot['y']]
        cells=_recover_faint_missing(tab,row_positions,cols,tab.cells(row_positions,cols,.0065))
        page_rows=[];merchant_items=[];merchant_pages.append(merchant_items)
        for ix,(y,c) in enumerate(zip(ys,cells),1):
            # This exception is only for independently located dated
            # purchases, not a subtotal, retained fee or undated row.
            if (linked[ix-1] is not None and _pair_matches(c['date'],short_date)
                    and y not in getattr(tab,'_sh_retained_fee_rows',{})
                    and y not in getattr(tab,'_sh_undated_purchase_rows',set())):
                recovered=_recover_joined_merchant(tab,y,cols,c,sorted(set(row_positions)|set(subtotals)))
                if recovered is not None:c['merchant']=recovered
            loc=f'{label} {ix}행';row_error_start=len(r['errors']);merchant_errors=len(r['errors']);merchant=name_field(r,c['merchant'],loc+' 가맹점')
            merchant_confident=len(r['errors'])==merchant_errors
            retained_label=getattr(tab,'_sh_retained_fee_rows',{}).get(y)
            retained_fee=retained_label is not None
            annual_fee=not retained_fee and explicit_annual_fee(y,merchant,subtotals,tab,cols)
            date_errors=len(r['errors'])
            dt=field(r,c['date'],loc+' 이용일',short_date,not annual_fee)
            printed_date=bool(dt and len(r['errors'])==date_errors)
            visible_blank=bool(annual_fee and merchant_confident and not dt and len(r['errors'])==date_errors
                               and _verified_raw_cell_blank(tab,y,cols['date'],c['date']))
            native_blank=bool(visible_blank and native_date_blank_verified(doc,p,tab,y,cols['date']))
            financial_errors=len(r['errors'])
            retry=_recover_principal_native(doc,p,tab,y,cols['principal'],c['principal'],row_positions)
            if retry is not None:
                c['principal']=retry
                error(r,label+' '+ '\uc6d0\ubcf8 \uc6d0\uae08 \uc7ac\ud310\ub3c5 \uac80\ud1a0 \필\uc694')
            principal=field(r,c['principal'],loc+' 원금',won_amount,required=True)
            fee=field(r,c['fee'],loc+' 수수료',won_amount);adj=field(r,c['adj'],loc+' 혜택 금액',won_amount)
            remaining=field(r,c['remaining'],loc+' 잔액',won_amount)
            orig_text=best(c['orig'],tight) or ''
            fx=bool(re.fullmatch(r'[+-]?\d+(?:,\d{3})*\.\d{1,2}',orig_text))
            if fx:
                def fx_amount(s):
                    s=tight(s).replace('−','-')
                    return s if re.fullmatch(r'[+-]?\d+(?:,\d{3})*\.\d{1,2}',s) else None
                orig_text=field(r,c['orig'],loc+' 외화 이용금액',fx_amount,True)
                orig=None
            else:orig=field(r,c['orig'],loc+' 이용금액',won_amount)
            inst=field(r,c['inst'],loc+' 할부 기간/회차',_inst)
            kind=field(r,c['benefit'],loc+' 혜택 구분',tight) or None
            cancel=bool((orig is not None and orig<0) or (principal is not None and principal<0) or kind=='취소')
            # Installment purchase dates and adjustment dates may predate the
            # current bill's purchase window; do not reject historical originals.
            outside_window=bool(dt and window and (dt>window[1] or (dt<window[0] and not inst and not cancel)))
            if outside_window:
                error(r,loc+' 이용기간 밖 날짜');printed_date=False
            card=field(r,c['card'],loc+' 카드별칭',tight)
            # A fee row may print a purchase/original amount independently
            # of the billed principal (including a printed zero). Preserve
            # that source amount; do not require it to be structurally absent.
            # Both numeric reads must agree; date/card/installment blankness
            # still requires the unmodified raster and both reads absent.
            printed_original=orig is not None and not fx and _pair_matches(c['orig'],won_amount)
            original_proven=printed_original or _verified_raw_cell_blank(tab,y,cols['orig'],c['orig'])
            strict_blank_failures=[k for k in ('date','card','inst')
                                   if not _strict_printed_fee_blank(tab,y,cols[k],c[k])] if annual_fee and printed_original else []
            fee_row_verified=bool(visible_blank and principal is not None and _pair_matches(c['principal'],won_amount)
                                  and len(r['errors'])==financial_errors and original_proven and not strict_blank_failures
                                  and all(_verified_raw_cell_blank(tab,y,cols[k],c[k]) for k in ('card','inst')))
            if card and not re.fullmatch(r'(?:본인|가족|법인)[0-9*]{1,5}',card):
                error(r,loc+' 카드별칭 형식 미확인');card=None
            row=dict(page=pn,physical_row_id=linked[ix-1],statement_month=month,**month_evidence,date=dt,merchant=merchant or '',original_amount=orig,
                     statement_scope=f'p{pn}',date_source='printed' if printed_date else None,date_role='usage' if printed_date else None,
                     date_blank_eligible=bool(annual_fee and merchant_confident and not dt),date_blank_verified=fee_row_verified,
                     date_blank_evidence=('native_raw_render_blank' if native_blank else 'explicit_ancillary_section_visible_blank') if fee_row_verified else None,
                     period_end=direct_period[1] if direct_period else None,period_end_source='printed_installment_window' if direct_period else None,statement_card_verified=False,
                     billed_principal=principal,fee=fee,billed_amount=None if principal is None else principal+(fee or 0),
                     installment=inst,type='연회비' if annual_fee or retained_fee else ('취소' if cancel else ('해외' if fx else ('할부' if inst else '일시불'))),
                     card=card,cancel=cancel,benefit_type=kind,benefit_amount=adj,remaining=remaining,
                     installment_months=int(inst.split('/')[0]) if inst else None,installment_round=int(inst.split('/')[1]) if inst else None,
                     foreign_amount=orig_text if fx else None,source=f'p{pn}:{ix}')
            issues=collect_row_issues(r,row_error_start,loc,{'가맹점':'merchant','이용일':'date','원금':'billed_principal','수수료':'fee','혜택 금액':'benefit_amount','잔액':'remaining','외화 이용금액':'foreign_amount','이용금액':'original_amount','할부 기간/회차':'installment','혜택 구분':'benefit_type','카드별칭':'card'})
            for k in strict_blank_failures:
                label_k,key={'date':('이용일','date'),'card':('카드별칭','card'),'inst':('할부 기간/회차','installment')}[k]
                reason='인쇄 원액 연회비 원본 공란 강화 근거 미확증'
                error(r,loc+' '+label_k+' '+reason);issue_add(issues,key,reason)
            if retained_fee:
                # Preserve only independently re-read fields, including the
                # source sign and zero. Report incomplete scope even when every
                # number agrees; this branch can never be a normal approval.
                reason='연회비 인쇄 구간 소계 미확증: 원문 행 검토 필요'
                error(r,loc+' '+reason);row['note']=reason
                if not dt:issue_add(issues,'date',reason)
                if dt and not _pair_matches(c['date'],short_date):
                    issue_add(issues,'date','연회비 후보 이용일 복수 판독 미확증')
                    row['date_source']=None;row['date_role']=None
                if not merchant_confident or not _pair_matches(c['merchant'],tight) or tight(merchant)!=retained_label:
                    issue_add(issues,'merchant','연회비 후보 이름 복수 판독 미확증')
                    issue_add(issues,'type','연회비 후보 거래 구분 복수 판독 미확증')
                reads=[('billed_principal','principal',won_amount),('fee','fee',won_amount),
                       ('benefit_amount','adj',won_amount),('remaining','remaining',won_amount),
                       ('card','card',tight),('installment','inst',_inst),('benefit_type','benefit',tight)]
                reads.append(('foreign_amount','orig',fx_amount) if fx else ('original_amount','orig',won_amount))
                for name,col,norm in reads:
                    if row.get(name) not in (None,'') and not _pair_matches(c[col],norm):
                        issue_add(issues,name,'연회비 후보 원본 복수 판독 미확증')
            if y in getattr(tab,'_sh_undated_purchase_rows',set()):
                reason='이용일 물리행 미확증: 거래행 보존 및 원문 확인 필요'
                error(r,loc+' '+reason);issue_add(issues,'date',reason)
                row['date']=None;row['date_source']=None;row['date_role']=None
                row['date_blank_eligible']=False;row['date_blank_verified']=False;row['date_blank_evidence']=None
                # Require the same dual evidence as other retained review rows.
                for key,col,norm in [('merchant','merchant',tight),('card','card',tight),('billed_principal','principal',amount)]:
                    if not _pair_matches(c[col],norm):issue_add(issues,key,'누락 이용일 행 복수 판독 미확증')
            if principal is None:issue_add(issues,'billed_principal','필수 원금 미판독')
            if not merchant:issue_add(issues,'merchant','필수 가맹점 미판독')
            if not dt and not annual_fee:issue_add(issues,'date','필수 이용일 미판독')
            # A printed candidate outside the verified purchase window is
            # not a confirmed usage date. Keep its issue so review export
            # blanks the main cell; never substitute an ancillary date.
            if outside_window:
                issue_add(issues,'date','인쇄 이용기간 밖 날짜: 이용일 원문 재확인')
            elif dt and window and dt<window[0]:
                # Historical installment/cancellation can predate the window,
                # but only with independently readable supporting columns.
                historical_ok=bool((inst and 'installment' not in issues) or
                    (cancel and 'original_amount' not in issues and 'billed_principal' not in issues
                     and ((orig is not None and orig<0) or (principal is not None and principal<0))))
                if not historical_ok:
                    issue_add(issues,'date','이전 이용일의 할부·취소 근거 미확정')
                    row['date_source']=None;row['date_role']=None
            if period_conflict or month_conflict or (month is not None and not month_evidence['statement_month_basis']) or (month is None and month_evidence['printed_statement_month'] is not None):issue_add(issues,'statement_month','명세월 또는 인쇄 이용기간/출처 상충')
            optional={'fee':'fee','benefit_amount':'adj','remaining':'remaining','benefit_type':'benefit','card':'card','installment':'inst'}
            if not fx:optional['original_amount']='orig'
            # In a proven annual-fee section, card alias, original purchase
            # and installment fields are structurally not applicable. Both
            # readings must be absent; don't copy another transaction/card.
            structural_blanks=[]
            if fee_row_verified:
                for key,col in list(optional.items()):
                    if row.get(key) is None and key not in issues and _verified_raw_cell_blank(tab,y,cols[col],c[col]):
                        optional.pop(key,None);structural_blanks.append(key)
            blanks=optional_evidence(r,row,issues,tab,y,cols,c,loc,optional,.0065)+structural_blanks
            if 'installment' in issues:
                issue_add(issues,'installment_months','할부 기간/회차 미확인')
                issue_add(issues,'installment_round','할부 기간/회차 미확인')
            elif 'installment' in blanks:blanks.extend(['installment_months','installment_round'])
            if 'billed_principal' in issues or 'fee' in issues:
                issue_add(issues,'billed_amount','원금 또는 수수료 미확인')
            if any(k in issues for k in ('original_amount','billed_principal','benefit_type')):
                issue_add(issues,'type','거래 구분 근거 미확인')
                issue_add(issues,'cancel','취소 여부 근거 미확인')
            # Existing date issue remains unresolved; a corroborated
            # month/day candidate is only a review hint, never a source date.
            if 'date' in issues and row['physical_row_id'] and not annual_fee and not retained_fee:
                mmdd=_review_mmdd_candidate(c['date'])
                if mmdd:
                    issue_add(issues,'date',f'재판독 후보 {mmdd} (이용일 미확정)')
            row['field_issues']=issues;row['confirmed_blank_fields']=blanks
            if annual_fee and any(k in issues for k in ('billed_principal','fee','merchant','original_amount','card','installment')):
                row['date_blank_verified']=False;row['date_blank_evidence']=None
            page_rows.append(row)
            if not retained_fee and y not in getattr(tab,'_sh_undated_purchase_rows',set()):
                item=collect_merchant(tab,p,y,cols['merchant'],row,loc,c['merchant'])
                if item:merchant_items.append(item)
        section_start=subgroup_start=y0;section_evidence=True
        ordered_subtotals=sorted(subtotals)
        for sy,sc in zip(ordered_subtotals,_faint_cells(tab,ordered_subtotals,cols)):
            before_errors=len(r['errors']);kind=subtotals[sy]
            printed=name_field(r,sc['merchant'],label+' 표준 소계 이름')
            if tight(printed)!=kind:error(r,label+' 표준 소계 재확인 실패')
            expected=field(r,sc['principal'],label+' 구간 소계 원금',won_amount,required=True)
            if tab.img is not None and not _pair_matches(sc['principal'],won_amount):
                error(r,label+' 구간 소계 원금 복수 판독 미확증');expected=None
            # Nested single-payment subtotals use their preceding subgroup.
            # A major single-payment total spans all of those subgroups; it
            # must not restart after the last nested subtotal.
            lo=subgroup_start if kind in _NESTED_TOTALS else section_start
            actual=verified_sum([row for y,row in zip(ys,page_rows) if lo<y<sy],'billed_principal',strict=tab.img is not None)
            check(r,label+' '+kind+' 원금',expected,actual)
            if len(r['errors'])!=before_errors or expected is None or expected!=actual:section_evidence=False
            subgroup_start=sy
            if kind in _MAJOR_TOTALS:section_start=sy
        tc=cells[-1]
        n=field(r,tc['orig'],label+' 건수',_count,True)
        sums={}
        for key,col in [('billed_principal','principal'),('fee','fee'),('benefit_amount','adj'),('remaining','remaining')]:
            ex=field(r,tc[col],label+' 총합계',won_amount,required=key=='billed_principal')
            ac=verified_sum(page_rows,key,strict=tab.img is not None)
            if ex is not None or ac is None or ac or key=='billed_principal':check(r,label+' '+{'billed_principal':'원금','fee':'수수료','benefit_amount':'혜택','remaining':'잔액'}[key],ex,ac,key,pn)
            sums[key]=ex
        check(r,label+' 이용건수',n,len(page_rows),'rows',pn)
        # Verify the independent cardholder summary (the printed payment includes fee).
        upper=[z for z in ts if z['y']<head['y']-.007]
        hpay=[won_amount(z['t']) for z in upper if z['x']>.75 and tight(z['t']).endswith('원')]
        hcount=[_count(z['t']) for z in upper if .60<z['x']<.88 and _count(z['t']) is not None]
        if len(hpay)==len(hcount)==1:
            check(r,label+' 상단 결제금액',hpay[0],verified_sum(page_rows,'billed_amount',strict=tab.img is not None),'billed_amount',pn)
            check(r,label+' 상단 이용건수',hcount[0],len(page_rows),'rows',pn)
        else:error(r,label+' 상단 결제금액/이용건수 미확인')
        scope_checks=r['checks'][page_check_start:]
        # Unresolved optional details on other rows still block confirmed
        # monetary totals, but do not revoke this proven fee row's own
        # original date absence. Its date evidence depends on exact period,
        # section and whole-statement principal/count independently verified.
        date_scope_checks=[c for c in scope_checks if c.get('metric') in (None,'rows','billed_principal')]
        # Optional billing month is not the physical statement identity. A
        # direct, unconflicted purchase period and the independent controls
        # can prove the annual-fee blank date without an inferred month.
        month_scope_ok=(month is None and month_evidence['printed_statement_month'] is None
                        or month is not None and bool(month_evidence['statement_month_basis']))
        scope_ok=(month_scope_ok and not month_conflict and bool(direct_period) and not period_conflict and section_evidence and n is not None and n==len(page_rows)
                  and len(hpay)==len(hcount)==1 and hcount[0]==len(page_rows)
                  and all(c['ok'] for c in date_scope_checks))
        for ix,row in enumerate(page_rows,1):
            if row.get('type')!='연회비' or row.get('date') is not None:continue
            if not scope_ok:
                row['date_blank_eligible']=False
                row['date_blank_verified']=False
                row['date_blank_evidence']=None
            if not row.get('date_blank_verified'):
                error(r,f'{label} {ix}행 연회비 원문 날짜 공란 복수 근거 미확증')
                issue_add(row['field_issues'],'date','연회비 원문 날짜 공란 복수 근거 미확증')
        r['rows']+=page_rows;r['covered_pages'].append(pn)
    resolve_merchants(r,merchant_pages)
    duplicate_pages(r)
    if not r['rows']:error(r,'판독된 거래행 없음')
    return r
