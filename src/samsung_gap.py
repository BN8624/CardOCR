"""Independent Samsung page retention in incomplete REVIEW.
No page renumbering, no prior/following page context, no inferred end date.
"""
from dispatch import identify
from samsung_parser import parse,card_identity
from fee_date_policy import apply_blank_adjustment_dates

def _signature(pg):
    ts=tuple(sorted(str(t.get('text','')) for t in pg['tokens']))
    return ts if len(ts)>=15 else None
def parse_gapped(doc):
    pages=doc.get('pages')
    if doc.get('schema')!=1 or not isinstance(pages,list) or not pages:raise ValueError('형식 오류')
    if not any(p.get('page_error') for p in pages):raise ValueError('독립 검토 범위 아님')
    if any(p.get('page')!=i+1 or not p.get('width',0)>0 or not p.get('height',0)>0 for i,p in enumerate(pages)):raise ValueError('원본 쪽 순서 불일치')
    out=dict(schema=1,issuer='SAMSUNG',layout='삼성 일부 원본 독립 페이지 검토',source_page_count=len(pages),rows=[],adjustments=[],checks=[],warnings=[],errors=['원본 일부 페이지 판독 미완료 — 독립 검증된 페이지만 검토용으로 보존했습니다.'],covered_pages=[],excluded_pages=[],unread_pages=[],physical_pages=[],physical_required_pages=[])
    seen=set();scopes={}
    def exclude(n,why):
        out['unread_pages'].append(dict(page=n,reason=why));out['errors'].append(f'원본 {n}쪽: {why}')
    for pg in pages:
        n=pg['page']
        if pg.get('page_error'):
            if pg['page_error'] not in ('empty_ocr','invalid_ocr') or pg.get('tokens'):raise ValueError('원본 페이지 오류 표현 불일치')
            exclude(n,'OCR 판독 미완료; 행수 및 금액 미확인')
            continue
        if not pg.get('tokens'):raise ValueError('정상 페이지 토큰 없음')
        local,scores=identify({'schema':1,'pages':[pg]})
        if local!='SAMSUNG' or not scores['SAMSUNG']['brand'] or not scores['SAMSUNG']['layout_hits']:
            exclude(n,'독립 카드사 및 표 머리글 확인 필요');continue
        sig=_signature(pg)
        if sig is not None and sig in seen:
            exclude(n,'독립 페이지 전체 OCR 반복; 중복 의심 자료는 부분 금액에 포함하지 않음');continue
        r=parse({'schema':1,'pages':[pg]})
        rows=r.get('rows',[]);checks=r.get('checks',[])
        months={x.get('statement_month') for x in rows}
        cards={card_identity(x.get('card') or '') for x in rows}
        independently_verified=bool(rows and checks and not r.get('errors') and r.get('covered_pages')==[n]
            and all(c.get('ok') is True and c.get('page')==n for c in checks)
            and len(months)==1 and None not in months and '' not in cards
            and all(x.get('page')==n and x.get('statement_scope')==f'SAMSUNG:page:{n}' and x.get('period_end_source')=='printed_installment_window' and x.get('period_end') and not x.get('field_issues') for x in rows))
        if not independently_verified:
            exclude(n,'독립 명세기간·카드·상세 구조 및 인쇄 합계 확인 불충분');continue
        month=next(iter(months))
        if cards & scopes.get(month,set()):
            exclude(n,'동일 이용기간 종료월·카드 범위 중첩; 합계를 중복 포함하지 않음');continue
        scopes.setdefault(month,set()).update(cards)
        if sig is not None:seen.add(sig)
        # Proven per-page controls remain visible, but don't enable reverse
        # inference. Exact printed period only, no max-date fallback.
        for c in checks:c['candidate_scope_verified']=False
        for x in rows:
            note=x.get('note')
            x['note']=((note+' / ') if note else '')+f'부분검토 원본 {n}쪽(다른 쪽과 연결하지 않음)'
        out['rows'].extend(rows);out['checks'].extend(checks);out['covered_pages'].append(n)
        out['physical_pages'].extend(r.get('physical_pages',[]));out['physical_required_pages'].extend(r.get('physical_required_pages',[]))
        out['warnings'].extend(r.get('warnings',[]))
        out['warnings'].append(f'원본 {n}쪽 독립 검증, 전체 원본 완전성 확인 안 됨')
    if not out['rows']:out['errors'].append('독립 검증 자료 없음')
    return apply_blank_adjustment_dates(out)
