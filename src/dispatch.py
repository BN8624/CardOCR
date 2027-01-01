"""Offline issuer identification and parser dispatch; no external calls."""
from __future__ import annotations
import importlib
import re
from typing import Any

MODULES = {"NH":"nh_parser", "SHINHAN":"shinhan_parser", "HYUNDAI":"hyundai_parser",
           "SAMSUNG":"samsung_parser","KB":"kb_parser"}
BRANDS = {"NH":("NH농협카드","농협카드","NHCARD"),
          "SHINHAN":("신한카드","SHINHANCARD"),
          "HYUNDAI":("현대카드","HYUNDAICARD"),
          "SAMSUNG":("삼성카드","SAMSUNGCARD"),
          "KB":("KB국민카드","국민카드","KBCARD")}
# Layout fingerprints: combinations of printed headings, not names/amounts of sample transactions.
LAYOUTS = {"NH":[("청구예정액",2),("당월원금",2),("당월결제원금",2),("당월수수료",2),("이용기간",1),("당월청구금액",2),("당월결제금액",1),("청구원금",2),("할부회차",1),("이번달입금하실금액",3),("당월결제하실금액",3),("혜택금액혜택",2)],
           "SHINHAN":[("이번달내실금액",4),("결제후잔액",2),("이용혜택",1),("캐쉬백포인트상세내역",4),("캐시백포인트상세내역",4),("이용혜택구분",2),("당월거래내역",4),("현지사용액",2),("입금회차",2)],
           "HYUNDAI":[("예상적립할인",5),("결제상세",3),("총결제금액",2),("적립할인율",4),("결제후잔액",1)],
           "SAMSUNG":[("할부가격",4),("결제후남은금액",4),("포인트명",2),("이용혜택",1),("15888700",3),("삼성카드이용시유의사항",4)],
           "KB":[("카드별이용금액",4),("카드이용미포함내역",4),("적립예정포인트리",4),("포인트리",2),("가맹점소재지",2)]}
def compact(text: Any)->str:
    return re.sub(r"[^0-9A-Za-z가-힣]", "",str(text)).upper()
def identify(doc: dict)->tuple[str|None,dict]:
    texts=[]; head=[]; nonmerchant=[]; nonmerchant_head=[]; strict_nh=False
    from nh_parser import coverless_merchant_indices,coverless_notice_indices
    for page in doc.get("pages",[]):
        tokens=page.get("tokens",[])
        ignored=set()
        if (tokens and isinstance(page.get('width'),int) and page['width']>0
            and isinstance(page.get('height'),int) and page['height']>0):
            try:
                strict,ignored=coverless_merchant_indices(page)
                strict_nh |= strict
                if strict:ignored |= coverless_notice_indices(page)
            except (KeyError,TypeError,ValueError,IndexError,OverflowError):
                # Optional routing evidence must not promote malformed OCR.
                ignored=set()
        sorted_tokens=sorted(enumerate(tokens),key=lambda q:(q[1].get("box",[0,0,0,0])[1]//max(page.get("height",1)/90,1),q[1].get("box",[0,0,0,0])[0]))
        for i,t in sorted_tokens:
            v=compact(t.get("text",""))
            texts.append(v)
            # Separator prevents artificial concatenation across an ignored token.
            nonmerchant.append('|' if i in ignored else v)
            if t.get("box",[0,0,0,0])[1]<page.get("height",1)*0.30:
                head.append(v);nonmerchant_head.append('|' if i in ignored else v)
    joined="".join(texts); top="".join(head)
    other_joined="".join(nonmerchant);other_top="".join(nonmerchant_head)
    scores={}
    for issuer,brands in BRANDS.items():
        brand_top,brand_joined=(top,joined) if issuer=='NH' else (other_top,other_joined)
        brand_score=max((8 if compact(b) in brand_top else 5 if compact(b) in brand_joined else 0 for b in brands),default=0)
        # A brand token alone may be a transaction merchant. Require a layout feature or two independent structural cues.
        features=[(key,weight) for key,weight in LAYOUTS[issuer] if compact(key) in joined]
        structural=sum(weight for _,weight in features)
        evidence=brand_score+structural
        scores[issuer]={"score":evidence,"layout_hits":len(features),"brand":bool(brand_score),
                        "eligible": (brand_score>0 and len(features)>0) or (structural>=6 and len(features)>=2)}
    candidates=sorted(((v["score"],k) for k,v in scores.items() if v["eligible"]),reverse=True)
    if strict_nh:scores['NH']['strict_coverless_detail']=True
    if not candidates and not any(v['brand'] for k,v in scores.items() if k!='NH'):
        if strict_nh:
            # Layout-specific fallback is review-only in the NH parser.
            scores['NH'].update(score=max(scores['NH']['score'],6),eligible=True)
            return 'NH',scores
    if not candidates or (len(candidates)>1 and candidates[0][0]-candidates[1][0]<3):return None,scores
    return candidates[0][1],scores
def validate_doc(doc):
    if doc.get("schema")!=1 or not isinstance(doc.get("pages"),list) or not doc["pages"]:
        raise ValueError("OCR 결과 형식이나 페이지 수를 확인할 수 없습니다.")
    for i,p in enumerate(doc["pages"],1):
        if p.get("page")!=i or not p.get("tokens") or not isinstance(p.get("width"),int) or not isinstance(p.get("height"),int) or p["width"]<=0 or p["height"]<=0:
            raise ValueError("OCR 페이지 순서 또는 인식 자료가 완전하지 않습니다.")
def parse_document(doc:dict, issuer:str="auto")->dict:
    validate_doc(doc);auto,scores=identify(doc)
    if issuer=="auto":
        if auto is None:
            raise ValueError("카드사를 안전하게 자동 판별하지 못했습니다. 원본 카드사를 직접 선택한 뒤 다시 변환하세요.")
        issuer=auto
    if issuer not in MODULES:raise ValueError("지원 카드사가 아닙니다.")
    module=importlib.import_module(MODULES[issuer])
    if issuer=="HYUNDAI":
        import hyundai_compact
        import hyundai_billing
        if hyundai_compact.match(doc) and hyundai_billing.match(doc):
            raise ValueError("현대 서식 후보가 서로 충돌합니다. 원본 범위를 확인하세요.")
        if hyundai_compact.match(doc):module=hyundai_compact
        elif hyundai_billing.match(doc):module=hyundai_billing
    result=module.parse(doc)
    if module.__name__=="nh_parser":
        from nh_physical import add_physical_evidence
        result=add_physical_evidence(doc,result)
    if module.__name__=="hyundai_parser":
        from hyundai_legacy_attach import attach
        result=attach(doc,result)
    if not isinstance(result,dict):
        raise ValueError("서식 처리 결과를 확인할 수 없습니다.")
    if result.get("issuer")!=issuer:
        raise ValueError("선택한 카드사와 파서가 반환한 카드사가 다릅니다.")
    from lane_attach import supplement
    result=supplement(doc,result)
    result["schema"]=1
    result["source_page_count"]=len(doc["pages"])
    result.setdefault("warnings",[])
    # Exact whole-page repeat is an ambiguity, not a reason to drop same-day purchases.
    seen={};text_seen={}
    for pg in doc["pages"]:
        # Retain punctuation and sign; equality of OCR tokens and relative positions is a safeguard.
        sig=tuple(sorted((str(t.get("text","")),tuple(round(v / (pg["width"] if j%2==0 else pg["height"])*1000) for j,v in enumerate(t.get("box",[])))) for t in pg["tokens"]))
        same_coord=sig in seen
        if same_coord:result.setdefault("errors",[]).append(f'원본 {seen[sig]}·{pg["page"]}쪽 전체 판독 결과가 같아 중복 스캔 확인이 필요합니다.')
        else:seen[sig]=pg["page"]
        # OCR coordinates can shift slightly on repeated scans. A complete
        # identical text multiset (at least 15 tokens) is also suspicious.
        ts=tuple(sorted(str(t.get("text","")) for t in pg["tokens"]))
        if len(ts)>=15 and ts in text_seen and not same_coord:result.setdefault("errors",[]).append(f'원본 {text_seen[ts]}·{pg["page"]}쪽 전체 판독 문자열 반복 확인이 필요합니다.')
        elif len(ts)>=15:text_seen[ts]=pg["page"]
        page_issuer,page_scores=identify({"schema":1,"pages":[pg]})
        if issuer!='NH' and page_scores['NH'].get('strict_coverless_detail'):
            result.setdefault("errors",[]).append(f'{pg["page"]}쪽에 NH 상세표 구조 근거가 있어 명세서를 분리해야 합니다.')
        elif page_issuer and page_issuer!=issuer and page_scores[page_issuer]["score"]>=8:
            result.setdefault("errors",[]).append(f'{pg["page"]}쪽에 다른 카드사 서식 근거가 있어 명세서를 분리해야 합니다.')
    if auto and auto!=issuer:
        # A manually changed issuer must never silently override conflicting evidence.
        result.setdefault("errors",[]).append("수동 선택 카드사와 자동 판별 결과가 다릅니다.")
    from fee_date_policy import apply_blank_adjustment_dates
    return apply_blank_adjustment_dates(result)
