"""Hyundai full billing statement, 10-column ruled detail diagnostic.

The billing cover plus aligned repeated headings distinguish this layout from
standalone compact or 11-column detail extracts. Unread fields remain blank.
No final workbook: independent raster data cells, coverage and totals must be
validated before promoting this experimental path.
"""
import re
from statistics import median
from card_table import page_tokens,tight,amount,start,check,error,cluster
from hyundai_parser import _date,printed_billing_evidence,resolve_billing_month,month_metadata,verified_periods

def header(pg):
    ts=page_tokens(pg)
    cards=[z for z in ts if tight(z['t'])=='이용카드' and .08<z['y']<.7]
    hits=[]
    for card in cards:
        y=card['y'];line=[v for v in ts if abs(v['y']-y)<.018]
        # Printed card column is exact; layout-relative neighbors provide
        # corroborating geometric evidence, not OCR correction of real data.
        date=[v for v in line if card['x']-.15<v['x']<card['x']-.045 and tight(v['t']) in ('이용일','이용','이')]
        merchant=[v for v in line if card['x']+.07<v['x']<card['x']+.18 and tight(v['t']).startswith('이용가')]
        orig=[v for v in line if card['x']+.19<v['x']<card['x']+.32 and tight(v['t']).startswith(('이용금','이용급'))]
        balance=[v for v in line if card['x']+.51<v['x']<card['x']+.64 and '결제' in tight(v['t'])]
        fee=[v for v in line if card['x']+.60<v['x']<card['x']+.76 and any(k in tight(v['t']) for k in ('이자','수수','(이'))]
        if not all((date,merchant,orig,balance,fee)):continue
        x0=date[0]['x'];xm=merchant[0]['x'];xa=orig[0]['x'];xb=balance[0]['x'];xf=fee[0]['x']
        # affine scale from two separated headings; prohibit major drift
        scale=(xf-x0)/(.879-.111);shift=x0-scale*.111
        if not .8<scale<1.2 or abs(shift)>.08:continue
        if abs(xm-(scale*.327+shift))>.035 or abs(xa-(scale*.459+shift))>.035 or abs(xb-(scale*.795+shift))>.045:continue
        hits.append((y,scale,shift))
    return hits[0] if len(hits)==1 else None

def match(doc):
    pages=doc.get('pages',[])
    if not pages:return False
    first=page_tokens(pages[0])
    cover=any(z['y']<.42 and '이용대금명세서' in tight(z['t']) for z in first)
    return bool(cover and header(pages[0]) and sum(header(p) is not None for p in pages)>=1)

def _int(ts):
    if len(ts)!=1:return None
    return amount(ts[0]['t'])

def parse(doc):
    r=start('HYUNDAI','현대 이용대금명세서 10열 청구 상세표(시험)')
    verified=verified_periods(doc,r);used=set()
    # Full billing cover is not a separate transaction page. Only dated
    # rows under verified detail headers are eligible.
    for pg in doc.get('pages',[]):
        no=pg['page'];ts=page_tokens(pg);head=header(pg)
        if head is None:error(r,f'{no}쪽 10열 표머리 근거 미확인');continue
        top,scale,shift=head
        user_month=None
        if no in verified:
            used.add(no);user_month,_=verified[no]
        ym,period_source,period_error=resolve_billing_month(printed_billing_evidence(pg,top),user_month)
        if period_error:error(r,f'{no}쪽 {period_error}')
        b=[scale*v+shift for v in (.065,.151,.263,.407,.524,.550,.600,.655,.744,.852,.95)]
        # actual printed order: date, card, merchant, original, round,
        # benefit rate, benefit, payment, balance, fee
        totals=[z for z in ts if z['y']>top+.02 and b[2]<=z['x']<b[3] and ('총합계' in tight(z['t']) or '소계' in tight(z['t']))]
        final=[z for z in totals if '총합계' in tight(z['t'])]
        limit=min((z['y'] for z in totals),default=.94)
        anchors=[z for z in ts if top+.018<z['y']<limit-.003 and b[0]<=z['x']<b[1] and _date(z['t'])]
        ys=cluster([v['y'] for v in anchors],.008)
        if not ys:error(r,f'{no}쪽 거래일 행 미확인')
        rows=[]
        for y in ys:
            line=[v for v in ts if abs(v['y']-y)<.008]
            cells=[[v for v in line if a<=v['x']<z] for a,z in zip(b,b[1:])]
            dates=[_date(v['t']) for v in cells[0] if _date(v['t'])]
            dt=dates[0] if len(dates)==1 else None
            merchant=' '.join(v['t'] for v in sorted(cells[2],key=lambda v:v['x']))
            original=_int(cells[3]);round_no=_int(cells[4]);benefit=_int(cells[6]);bill=_int(cells[7]);rem=_int(cells[8]);fee=_int(cells[9])
            if dt is None or not merchant or original is None or bill is None or fee is None:error(r,f'{no}쪽 거래 필수 칸 미확인')
            if dt and len(dt)!=10:error(r,f'{no}쪽 거래연도 미확인')
            if dt and len(dt)==10 and ym and dt[:7]>ym:error(r,f'{no}쪽 이용일이 청구월 이후')
            # The printed heading is 회차 alone, not installment duration.
            field_issues={k:['10열 청구표 원본 셀 독립 재판독 미완'] for k in ('date','merchant','original_amount','billed_principal','fee','billed_amount','benefit_amount','remaining','installment_round','installment_months','cancel','type')}
            if period_error:field_issues['statement_month']=[period_error]
            if dt and len(dt)==10 and ym and dt[:7]>ym:field_issues['date'].append('청구월 이후 거래일')
            if not dt or len(dt)!=10:field_issues['date'].append('이용일 연도 미확정')
            rows.append(dict(field_issues=field_issues,confirmed_blank_fields=[],source=f'{no}쪽 y={y:.5f}',page=no,date=dt,**month_metadata(ym,period_source),merchant=merchant,card=None,period_source=period_source,segment_start_page=no,
                original_amount=original,billed_principal=bill,fee=fee,billed_amount=None,
                installment_months=None,installment_round=round_no,benefit_amount=benefit,remaining=rem,
                cancel=bool(original is not None and original<0),type='취소' if original is not None and original<0 else '이용',
                note='10열 청구표 진단 전용: 회차·결제금액 의미 및 수수료 검산 미확정'))
        r['rows'].extend(rows);r['covered_pages'].append(no)
        # Only final printed grand total, never treat an interim subtotal as final.
        if len(final)==1:
            line=[v for v in ts if abs(v['y']-final[0]['y'])<.008]
            e=_int([v for v in line if b[7]<=v['x']<b[8]])
            if all(v['billed_principal'] is not None for v in r['rows']):
                check(r,'원문 최종 총합계 결제금액',e,sum(v['billed_principal'] for v in r['rows']),'billed_principal')
            else:error(r,'원문 최종 총합계 거래 결제금액 미검산')
            efee=_int([v for v in line if b[9]<=v['x']<b[10]])
            if all(v['fee'] is not None for v in r['rows']):
                check(r,'원문 최종 총합계 수수료',efee,sum(v['fee'] for v in r['rows']),'fee')
            else:error(r,'원문 최종 총합계 수수료 미검산')
            counts=[int(m[1]) for v in line for m in re.finditer(r'(\d+)건',tight(v['t']))]
            if len(counts)==1:
                check(r,'원문 최종 총합계 건수',counts[0],len(r['rows']),'rows')
            else:error(r,'원문 최종 총합계 건수 미확인')
    if len(r['covered_pages'])!=len(doc.get('pages',[])):error(r,'10열 청구표와 다른 서식 또는 미확인 페이지가 섞였습니다.')
    if set(verified)-used:error(r,'사용자 확인 구간의 시작 쪽 원문 불일치')
    error(r,'10열 청구 상세표의 거래 범위·독립 이미지 칸·총합계 및 조정 행 미검증')
    return r
