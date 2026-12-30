"""Review-only, per-page/segment recovery after confirmed OCR page failures.
Never reassign physical page numbers or infer context through a recognition gap.
"""
from dispatch import identify,parse_document
from fee_date_policy import apply_blank_adjustment_dates

def checked_pages(doc):
    pages=doc.get('pages')
    if doc.get('schema')!=1 or not isinstance(pages,list) or not 1<=len(pages)<=200:
        raise ValueError('원본 페이지 범위 확인 실패')
    bad={}
    for i,p in enumerate(pages,1):
        if p.get('page')!=i or type(p.get('width')) is not int or type(p.get('height')) is not int or min(p['width'],p['height'])<=0:
            raise ValueError('원본 쪽번호 또는 크기 확인 실패')
        err=p.get('page_error')
        if err:
            if err not in ('empty_ocr','invalid_ocr') or p.get('tokens')!=[]:
                raise ValueError('원본 미판독 쪽 정보 충돌')
            bad[i]='해당 원본 쪽의 OCR 글자 또는 위치를 확인하지 못했습니다.'
        elif not p.get('tokens'):raise ValueError('정상 인식 쪽의 글자 없음')
    if not bad:raise ValueError('미판독 쪽 없음')
    return pages,bad

def empty(doc,issuer):
    return dict(schema=1,issuer=issuer,layout='일부 원본 페이지 미판독 검토',source_page_count=len(doc['pages']),rows=[],adjustments=[],checks=[],warnings=[],errors=[],covered_pages=[],excluded_pages=[],unread_pages=[],physical_pages=[],physical_required_pages=[])

def signature(p):
    # Whole-page repeated evidence only; identical purchases at distinct rows
    # are never deduplicated on their transaction values.
    a=tuple(sorted(str(t.get('text','')) for t in p['tokens']))
    return a if len(a)>=15 else None

def shinhan(doc,good):
    from shinhan_parser import parse
    out=empty(doc,'SHINHAN'); seen=set()
    for pg in good:
        n=pg['page'];per,scores=identify({'schema':1,'pages':[pg]})
        if per!='SHINHAN':
            out['unread_pages'].append({'page':n,'reason':'독립 신한 서식 근거 불충분 또는 충돌'})
            continue
        sig=signature(pg)
        if sig is not None and sig in seen:
            out['unread_pages'].append({'page':n,'reason':'원본 전체 글자 판독이 반복되어 중복 여부 확인 필요'})
            continue
        r=parse({**doc,'pages':[pg]})
        rows=r.get('rows',[])
        if not rows or r.get('covered_pages')!=[n] or any(x.get('page')!=n or x.get('statement_scope')!=f'p{n}' for x in rows):
            out['unread_pages'].append({'page':n,'reason':'독립 명세서 거래행 및 원본 위치 미확정'})
            continue
        if sig is not None:seen.add(sig)
        for c in r.get('checks',[]):c['candidate_scope_verified']=False
        for x in rows:
            note=x.get('note')
            x['note']=((note+' / ') if note else '')+f'부분검토 원본 {n}쪽(다른 쪽과 연결하지 않음)'
        for k in ('rows','checks','errors','warnings','covered_pages','excluded_pages','physical_pages','physical_required_pages'):
            out[k].extend(r.get(k,[]))
    return apply_blank_adjustment_dates(out)

def finish(result,pages,bad):
    result['source_page_count']=len(pages)
    result.setdefault('errors',[]).append('원본 일부 미판독: 문서 전체 범위·원문 총계·거래 완전성 검토필요')
    covered=set(result.get('covered_pages',[]));excluded={x['page'] for x in result.get('excluded_pages',[])}
    reasons={x['page']:x['reason'] for x in result.get('unread_pages',[])}
    if covered&excluded or set(bad)&(covered|excluded) or set(reasons)&(covered|excluded):
        raise ValueError('읽은 쪽과 미확정 쪽 범위가 충돌합니다.')
    for p in pages:
        n=p['page']
        if n not in covered|excluded:reasons.setdefault(n,bad.get(n,'독립 상세/명세서 구간의 거래 완전성 근거 미확정'))
    result['unread_pages']=[dict(page=n,reason=why) for n,why in sorted(reasons.items())]
    # A recognition gap is never proof of full document scope.
    for c in result.get('checks',[]):c['candidate_scope_verified']=False
    for row in result.get('rows',[])+result.get('adjustments',[]):
        if row.get('date_source')=='policy_latest_printed':
            row.setdefault('field_issues',{}).setdefault('date',[]).append('일부 원본 쪽 미판독으로 동일 명세서 이용일 최댓값 확정 불가')
            old=row.get('note') or ''
            row['note']=old.replace('이용일: 업무규칙(동일 명세서·카드 원문 이용일 최댓값)','이용일 업무규칙 근거 미확정')
            row.update(date=None,date_source=None,date_role=None,policy_evidence_date=None,date_blank_verified=False)
    return result

def parse_gapped(doc,issuer):
    pages,bad=checked_pages(doc)
    good=[p for p in pages if p['page'] not in bad]
    detected,_=identify({'schema':1,'pages':good})
    # Manual selection may retain independently verified matching pages only;
    # a conflicting other-card page is never relabelled as the selected issuer.
    chosen=detected if issuer=='auto' else issuer
    independent_match=bool(chosen and any(identify({'schema':1,'pages':[p]})[0]==chosen for p in good))
    if not chosen or (issuer=='auto' and detected is None) or (issuer!='auto' and not independent_match):
        res=empty(doc,'UNKNOWN');res['errors'].append('미판독 이후 카드사 범위를 독립 확인하지 못했습니다.')
    elif chosen=='SHINHAN':res=shinhan(doc,good)
    elif chosen=='SAMSUNG':
        from samsung_gap import parse_gapped as parse_samsung
        res=parse_samsung(doc)
    elif chosen=='NH':
        from nh_gap import recover_review
        res=recover_review(doc,len(pages),set(bad),True,{p['page']:p['image_path'] for p in good if p.get('image_path')})
    else:
        # No new salvage of unknown multi-page contexts for other issuers.
        # Retain just the contiguous readable prefix under the old policy.
        prefix=[p for p in good if p['page']<min(bad)]
        if not prefix:res=empty(doc,chosen)
        else:
            try:res=parse_document({**doc,'pages':prefix},chosen)
            except ValueError:res=empty(doc,chosen)
        res.setdefault('errors',[]).append('이 서식의 후단 독립 범위 검증은 지원하지 않아 앞쪽 인식 범위만 검토합니다.')
    if issuer!='auto' and detected!=chosen and res.get('rows'):
        res.setdefault('errors',[]).append('혼합 또는 충돌 카드사 근거: 독립 확인된 선택 카드사 쪽만 보존')
    return finish(res,pages,bad)
