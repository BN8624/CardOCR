"""NH detail page independent physical witness, additional veto only."""
from nh_gap import independent_rows
def add_physical_evidence(doc,result):
 if result.get('issuer')!='NH':raise ValueError('NH 전용 물리행 증거')
 by={p['page']:p for p in doc['pages']}
 if len(by)!=len(doc['pages']):raise ValueError('페이지 번호 반복')
 required=sorted(set(result.get('covered_pages',[])))
 result['physical_required_pages']=required
 result['physical_pages']=[]
 all_ids=set()
 for page in required:
  p=by.get(page);rows=[r for r in result['rows'] if r['page']==page]
  if p is None or not p.get('image_path'):
   result['errors'].append(f'{page}쪽 독립 원본 행 증거 미확정');continue
  centers=independent_rows(p,p['image_path'])
  if centers is None or len(centers)!=len(rows):
   result['errors'].append(f'{page}쪽 원본과 추출행 1:1 대응 미확정');continue
  # Only source pixel coordinate forms IDs, independent from values.
  inv=[f'{page}:{round(y*10000)}' for y in centers]
  if len(inv)!=len(set(inv)) or any(x in all_ids for x in inv):
   result['errors'].append(f'{page}쪽 독립 물리행 ID 충돌');continue
  all_ids.update(inv);result['physical_pages'].append({'page':page,'row_ids':inv})
  for row in rows:
   y=row.get('source_y')
   matches=[identity for pos,identity in zip(centers,inv) if isinstance(y,(int,float)) and abs(y-pos)<=.0065]
   if len(matches)==1:
    row['physical_row_id']=matches[0]
    proof=row.get('installment_date_evidence')
    if proof and proof.get('row_id')=='pending':proof['row_id']=matches[0]
   else:result['errors'].append(f'{page}쪽 최종 행의 독립 원본 위치 대응 미확정')
 return result
