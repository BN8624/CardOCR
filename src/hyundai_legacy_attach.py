"""Attach independent image-derived witness inventory to final rows.

Explicitly numbered multi-page ruled segments require independent enclosed rows on each page.
"""
from hyundai_legacy_physical import witness

def _roles(pages):
 """Printed page counters delimit the segment; no implicit page/year carry."""
 from hyundai_parser import _page_number,_top
 roles=[]; expected=1; total=None
 for pg in pages:
  marker=_page_number(pg)
  if marker is None:return None
  title,_,_=_top(pg)
  number,count=marker
  if number!=expected or (total is not None and count!=total):return None
  if (number==1)!=bool(title):return None
  roles.append("single" if count==1 else "start" if number==1 else "end" if number==count else "middle")
  total=count
  if number==count:expected=1;total=None
  else:expected+=1
 return roles if expected==1 else None

def attach(doc,result):
 pages=doc.get('pages',[])
 required=[p['page'] for p in pages]
 result['physical_required_pages']=required
 if required!=list(range(1,len(pages)+1)) or not pages:
  result.setdefault('errors',[]).append('11열 원본 페이지 순서 불일치');return result
 roles=[None] if len(pages)==1 else _roles(pages)
 if roles is None:
  result.setdefault('warnings',[]).append('현대 11열 다중 페이지 인쇄 쪽번호/구간 경계 미확인')
  result.setdefault('errors',[]).append('11열 원본 다중 페이지 증거 미확인')
  return result
 fingerprints=set()
 for pg,role in zip(pages,roles):
  page=pg['page'];h=pg['height']
  if role is not None:
   # Whole-page repeated pixels are independent duplicate evidence, even
   # when inconsistent OCR page-counter text appears to distinguish them.
   from PIL import Image
   import hashlib
   try:
    with Image.open(pg['image_path']) as im: fingerprint=(im.size,hashlib.sha256(im.convert('L').tobytes()).digest())
   except (KeyError,OSError,ValueError):
    result.setdefault('errors',[]).append(f'{page}: original raster unavailable');continue
   if fingerprint in fingerprints:
    result.setdefault('errors',[]).append(f'{page}: duplicate source raster');continue
   fingerprints.add(fingerprint)
  w=witness(pg) if role is None else witness(pg,role)
  if not w:
   result.setdefault('errors',[]).append(f'{page}쪽 11열 원본 행 경계 증거 미확인')
   continue
  rows=[r for r in result.get('rows',[]) if r.get('page')==page]
  ids=[a['id'] for a in w]
  result.setdefault('physical_pages',[]).append({'page':page,'row_ids':ids})
  assigned=[]
  for row in rows:
   y=row.get('source_y')
   if type(y) not in (int,float):
    result.setdefault('errors',[]).append(f'{page}쪽 11열 최종 행 위치 미확인');continue
   y=y/h
   matches=[a for a in w if a['top']+.001<y<a['bottom']-.001]
   if len(matches)==1:
    row['physical_row_id']=matches[0]['id'];assigned.append(matches[0]['id'])
   else:result.setdefault('errors',[]).append(f'{page}쪽 11열 최종 행 위치 모호')
  if assigned!=ids:result.setdefault('errors',[]).append(f'{page}쪽 11열 물리행 목록과 출력 순서/개수 불일치')
 return result
