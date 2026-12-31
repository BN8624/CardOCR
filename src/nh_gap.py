"""Complete independent NH segments before/after a recognition gap."""
from collections import Counter
import re
from nh_parser import normalize,folded,cover_data,alignment,period_on_page,parse,baseline_lines,generic,summary,_HEADERS,table_scope

def footer(tok):
 values=[]
 for t in tok:
  if t['y']>.90:values.extend((int(a),int(b)) for a,b in re.findall(r'\[(\d{1,3})/(\d{1,3})\]PAGE',folded(t['s']).upper()))
 return values[0] if len(values)==1 and 1<=values[0][0]<=values[0][1] else None
def cover(pg):
 tok=normalize(pg)
 c=cover_data(tok);f=footer(tok)
 if c is None:return None
 accounts=[]
 for t in tok:
  if '결제계좌' in folded(t['s']):accounts+=re.findall(r'\d{2,}[＊*●•]{2,}\d{2,}',folded(t['s']))
 brand=any(('농협' in folded(t['s']) or 'NH' in folded(t['s']).upper()) for t in tok if t['y']<.17)
 # A masked account is a scope crosscheck, not a card number; never infer card.
 if not brand or not c[0] or c[1] is None or not f or f[0]!=1 or f[1]<2 or len(accounts)!=1:return {'invalid':True}
 return {'month':c[0],'length':f[1],'account':accounts[0]}
def independent_rows(page,image_path):
 import cv2,numpy as np
 from statistics import median
 image=cv2.imread(str(image_path),cv2.IMREAD_GRAYSCALE)
 if image is None or image.shape!=(page['height'],page['width']):return None
 h,w=image.shape;tok=normalize(page)
 appendix,prefix,lines,bounds,only,ambiguous=table_scope(tok)
 if not bounds or only or ambiguous:return None
 try:top=max(t['bottom'] for t in prefix if t['y']<.16 and folded(t['s']) in _HEADERS)
 except ValueError:return None
 end=min((median(t['y'] for t in line)-.006 for line in lines if summary(line)),default=.947)
 if appendix.present:end=min(end,appendix.start)
 # Two independent source ink lanes. Reject unpaired or ambiguous physical lines.
 def lane(a,b):
  strip=image[:,round(a*w):round(b*w)]
  if strip.size==0:return []
  present=((strip<165).sum(1)>=max(2,round(w*.0014))).astype('uint8')[:,None]
  present=cv2.morphologyEx(present,cv2.MORPH_CLOSE,np.ones((max(2,round(h*.0012)),1),np.uint8))[:,0]
  spans=np.flatnonzero(np.diff(np.r_[0,present,0])).reshape(-1,2)
  return [(x+y)/(2*h) for x,y in spans if top<(x+y)/(2*h)<end and .003<=((y-x)/h)<=.017]
 date=lane(bounds[0]+.004,bounds[1]-.007)
 principal=lane(bounds[5]+.006,bounds[6]-.004)
 if not date or len(date)!=len(principal) or any(abs(x-y)>.005 for x,y in zip(date,principal)):return None
 # Locate extracted line independently from the parser's values; no strings
 # supplied as target OCR. Geometry mismatch is not repaired/deduplicated.
 extracted=[]
 for line in lines:
  y=median(t['y'] for t in line)
  if y<=top or y>=end:continue
  if summary(line):continue
  cells=generic(line,bounds)
  if cells['day'] or (cells['merchant'] and (cells['original'] or cells['principal'])):extracted.append(y)
 if len(extracted)!=len(date) or any(abs(a-b)>.0065 for a,b in zip(date,extracted)):return None
 return date

def recover_review(doc,physical_count,failed_pages,review=False,physical_images=None):
 if not review or not failed_pages or not physical_images:raise ValueError('독립 후단 복원은 일부 판독 실패 검토 모드에서만 허용')
 if type(physical_count) is not int or not 1<=physical_count<=200:raise ValueError('물리 쪽수 불명')
 by={}
 for p in doc.get('pages',[]):
  n=p.get('page')
  if type(n) is not int or not 1<=n<=physical_count or n in by:raise ValueError('쪽 대응 불명')
  if p.get('tokens'):by[n]=p
 missing=set(range(1,physical_count+1))-by.keys()
 if not missing or missing!=set(failed_pages):raise ValueError('쪽 결락 근거 모순')
 visible={n:cover(p) for n,p in by.items()}
 good={n:c for n,c in visible.items() if c and not c.get('invalid')}
 months=Counter(c['month'] for c in good.values())
 # Only preserve one-account, unambiguous statement scopes across all visible covers.
 accounts={c['account'] for c in good.values()}
 result=dict(schema=1,issuer='NH',layout='농협 독립 명세서 구간 검토',source_page_count=physical_count,
             rows=[],checks=[],errors=['일부 원본 쪽 판독 미완료. 전체 문서 범위/합계 미확정. 독립 표지와 연속 상세 구간만 검토용 보존.'],
             warnings=[],covered_pages=[],excluded_pages=[])
 result['unread_pages']=[{'page':n,'reason':'페이지 OCR 판독 실패'} for n in sorted(missing)]
 result['physical_pages']=[]
 result['physical_required_pages']=[]
 result['errors'].append('미판독 물리 쪽: '+', '.join(str(n) for n in sorted(missing)))
 for n,c in sorted(good.items()):
  if len(accounts)!=1 or months[c['month']]!=1:continue
  pages=list(range(n,n+c['length']))
  if any(j not in by for j in pages):continue
  # Entire independent segment has own printed position, detail headers,
  # exact date range, no nested cover; no inherited context.
  if any(visible[j] is not None or footer(normalize(by[j]))!=(j-n+1,c['length']) for j in pages[1:]):continue
  scopes={j:table_scope(normalize(by[j])) for j in pages[1:]}
  if any(v[5] or (v[3] is None and not v[4]) for v in scopes.values()):continue
  appendix_pages={j for j,v in scopes.items() if v[4]}
  if any(j not in physical_images for j in appendix_pages):continue
  details=[by[j] for j in pages[1:] if j not in appendix_pages]
  if not details:continue
  periods=[period_on_page(scopes[p['page']][1]) for p in details]
  if not periods[0] or any(q is not None and q!=periods[0] for q in periods):continue
  # Detect same-page repetition across visible source, independent of its numbering.
  signatures=[]
  for p in [by[j] for j in pages]:
   sig=tuple(sorted((folded(t['s']),round(t['x'],3),round(t['y'],3)) for t in normalize(p)))
   signatures.append(sig)
  other_sigs={tuple(sorted((folded(t['s']),round(t['x'],3),round(t['y'],3)) for t in normalize(p))) for j,p in by.items() if j not in pages}
  if len(set(signatures))!=len(signatures) or any(s in other_sigs for s in signatures):continue
  source_rows={}
  for p in details:
   key=p['page']
   if key not in physical_images:break
   measured=independent_rows(p,physical_images[key])
   if measured is None:break
   source_rows[key]=measured
  if len(source_rows)!=len(details):continue
  # Build the witness before reading the extracted rows. IDs use only
  # original physical page and independent ink-lane center, never row values.
  inventory={k:[f'{k}:{round(y*10000)}' for y in v] for k,v in source_rows.items()}
  flat_ids=[i for ids in inventory.values() for i in ids]
  if len(flat_ids)!=len(set(flat_ids)):continue
  r=parse({'schema':1,'pages':[by[j] for j in pages]})
  if not r['rows'] or not r['checks'] or not all(k['ok'] for k in r['checks']):continue
  # Limited review-only exception: the installment's MM/DD is known but
  # original year was never printed. Keep known fields only when the entire
  # independent statement and amount/physical-row proof is sound.
  date_errors=set()
  safe_fields=True
  for row in r['rows']:
   if row.get('statement_month')!=c['month']:safe_fields=False;break
   issues=row.get('field_issues') or {}
   if not issues:continue
   if (set(issues)!={'date'} or row.get('date') is not None
       or not row.get('installment') or not re.fullmatch(r'\d{2}/\d{2}',row.get('original_date') or '')
       or not issues['date'] or any(not why.startswith('할부 원거래 연도 미확정 (원문 월일 ') for why in issues['date'])):
    safe_fields=False;break
   date_errors.add(f"{row['source']}: 이용일 미확인")
  if not safe_fields or set(r['errors'])!=date_errors:continue

  if set(r['covered_pages'])!={p['page'] for p in details} or {a['page'] for a in r['excluded_pages']}!=({n}|appendix_pages):continue
  scope=f'nh-independent-cover-{n}'
  counts=Counter(row['page'] for row in r['rows'])
  if set(counts)!=set(source_rows) or any(counts[k]!=len(v) for k,v in source_rows.items()):continue
  seen=Counter()
  for row in r['rows']:
   pg=row['page'];i=seen[pg];seen[pg]+=1
   row['statement_scope']=scope
   # Internal stable physical position key; preserve original page.
   y=row.get('source_y')
   matches=[identity for pos,identity in zip(source_rows[pg],inventory[pg]) if isinstance(y,(int,float)) and abs(y-pos)<=.0065]
   if len(matches)==1:row['physical_row_id']=matches[0]
   else:row['physical_row_id']=None

  if any([v['physical_row_id'] for v in r['rows'] if v['page']==pg]!=ids for pg,ids in inventory.items()):continue
  result['physical_pages'] += [{'page':pg,'row_ids':ids} for pg,ids in sorted(inventory.items())]
  result['physical_required_pages'] += sorted(inventory)
  for k in r['checks']:
   k['statement_scope']=scope;k['candidate_scope_verified']=False
  result['rows']+=r['rows'];result['checks']+=r['checks'];result['errors']+=r['errors'];result['covered_pages']+=r['covered_pages'];result['excluded_pages']+=r['excluded_pages']
 reviewed=set(result['covered_pages'])|{z['page'] for z in result['excluded_pages']}
 unconfirmed=set(range(1,physical_count+1))-reviewed-missing
 if unconfirmed:
  result['errors'].append('독립 표지/연속 범위/행 근거가 불충분하여 보존하지 않은 물리 쪽: '+', '.join(str(n) for n in sorted(unconfirmed)))
  result['unread_pages'] += [{'page':n,'reason':'독립 표지/연속 상세 또는 물리행 근거 미확정'} for n in sorted(unconfirmed)]
 result['unread_pages'].sort(key=lambda item:item['page'])
 return result
