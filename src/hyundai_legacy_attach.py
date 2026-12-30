"""Attach independent image-derived witness inventory to final rows.

Only the single-page ruled 11-column layout with an explicit header and terminal
summary is covered. A multi-page stream is not inferred from this witness.
"""
from hyundai_legacy_physical import witness

def attach(doc,result):
 pages=doc.get('pages',[])
 if len(pages)!=1:
  result.setdefault('warnings',[]).append('연속 11열 원본 물리행 독립검증은 아직 미지원입니다.')
  return result
 pg=pages[0];result['physical_required_pages']=[pg['page']];w=witness(pg)
 if not w:
  result.setdefault('errors',[]).append('11열 원본 물리행 독립검증 근거 미확인')
  return result
 page=pg['page'];h=pg['height']
 result['physical_pages']=[{'page':page,'row_ids':[a['id'] for a in w]}]
 for row in result.get('rows',[]):
  if row.get('page')!=page or not isinstance(row.get('source_y'),(int,float)):
   result.setdefault('errors',[]).append('11열 원본 행 위치 대응 미확인');continue
  y=row['source_y']/h
  matches=[a for a in w if a['top']+.001<y<a['bottom']-.001]
  if len(matches)==1:row['physical_row_id']=matches[0]['id']
  else:result.setdefault('errors',[]).append('11열 원본 행 위치 대응 모호')
 return result
