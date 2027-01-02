"""Synthetic Hyundai A monetary-source boundary; no real statement values."""
import copy, hashlib, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import cv2
import numpy as np
from hyundai_compact import parse,header
from hyundai_compact_money import signed,sign_proof,micro_blank,lanes,_peripheral_region,source_cell_lanes,_grand_faint_uncertainty
from card_table import page_tokens
from dispatch import parse_document

W=1600;H=1600
# Fixed 5x7 synthetic glyphs: OCR outcomes are explicitly mocked in these
# evidence tests, but row geometry/sign strokes and cell boundaries are real
# source pixels. Avoid installed-font availability and Korean tofu boxes.
_DIGITS=(
    ('01110','11011','11011','11011','11011','11011','01110'),
    ('01100','11100','01100','01100','01100','01100','11111'),
    ('01110','11011','00011','00110','01100','11000','11111'),
    ('11110','00011','00011','01110','00011','00011','11110'),
    ('11011','11011','11011','11111','00011','00011','00011'),
    ('11111','11000','11000','11110','00011','00011','11110'),
    ('01110','11000','11000','11110','11011','11011','01110'),
    ('11111','00011','00110','00110','01100','01100','01100'),
    ('01110','11011','11011','01110','11011','11011','01110'),
    ('01110','11011','11011','01111','00011','00011','01110'),
)
_DASH=('00000','00000','00000','11111','00000','00000','00000')
_POINT=('00000','00000','00000','00000','00000','01100','01100')
_LABEL=('11110','11011','11111','11011','11111','11011','11110')

class PaleOuterRuleTests(unittest.TestCase):
    def test_sparse_rule_stays_outside_digits_and_rejects_unowned_ink(self):
        import numpy as np
        from hyundai_compact_money import _pale_outer_rule
        w,h,L,R=2480,600,939,1396
        top,bottom=482,489
        def dotted(scope=(0,w),y=486,rise=-12):
            im=np.full((h,w),255,np.uint8)
            for x in range(*scope):
                if x%13>=5:continue
                q=round(y+rise*(x-(L+R)/2)/w)
                im[q:q+2,x]=220
            return im
        def proof(im,a=448,b=478):return _pale_outer_rule(im,top,bottom,L,R,a,b,30)
        good=dotted()
        self.assertTrue(proof(good))
        dark=good.copy();dark[486,L+60:L+70]=190
        self.assertFalse(proof(dark))
        faint_digit=good.copy();faint_digit[482:488,L+50:L+54]=225
        self.assertFalse(proof(faint_digit))
        offstripe=good.copy();offstripe[482,L+330:L+340]=220
        self.assertFalse(proof(offstripe))
        aligned_dash=good.copy();aligned_dash[486,L+80:L+105]=220
        self.assertFalse(proof(aligned_dash))
        self.assertFalse(proof(dotted((L,R))))
        self.assertFalse(proof(dotted((0,L))))
        self.assertFalse(proof(good,475,486))
        two=good.copy();two=np.minimum(two,dotted(y=482))
        self.assertFalse(proof(two))
        # A pale rule does not allow the active numeric band to be edited.
        self.assertTrue(np.array_equal(good,dotted()))


    def test_pale_outer_witness_cannot_override_numeric_sign_or_digit_proof(self):
        from hyundai_compact_money import crop_box,read_proofs
        w,h,L,R=2480,3505,939,1396
        y=462/h;neighbors=[409/h,y,515/h];col=(L/w,R/w);x=1060
        im=np.full((h,w),255,np.uint8)
        for i in range(w):
            if i%13<5:
                q=round(486-12*(i-(L+R)/2)/w)
                im[q:q+2,i]=220
        def stamp(image,s,x,ink):
            for text in s:
                a=np.array([[v=='1' for v in row] for row in _glyph(text)],bool).repeat(4,0).repeat(4,1)
                image[448:476,x:x+20][a]=ink
                x+=24
            return x-4
        end=stamp(im,'600',x,0)
        owner=dict(t='600',s=.99,x=(x+end)/2/w,y=y,x0=(x-1)/w,x1=(end+1)/w,y0=447/h,y1=477/h)
        key=('r','original_amount')
        def confirm(image):
            # Deliberately wrong repeated OCR: same positive 600 everywhere.
            # Complete source-cell evidence must still veto a hidden sign or
            # leading glyph rather than approving the model's agreement.
            with patch('hyundai_compact_money._read_crops',side_effect=lambda ims,r:[('600',.99)]*len(ims)):
                return read_proofs(image,[owner],[(key,y,col)],neighbors)
        self.assertEqual(confirm(im),{key:600})
        for label,text,ink in [('dark minus','-',0),('pale minus','-',230),('leading digit','1',220)]:
            with self.subTest(label=label):
                a=im.copy();stamp(a,text,x-24,ink)
                self.assertEqual(confirm(a),{})
        a=im.copy();a[480:485,x-24:x-18]=220
        self.assertEqual(confirm(a),{})
        a=im.copy();a[482,x-24:x-14]=220
        self.assertEqual(confirm(a),{})
        # A tiny mark exactly coincident with a verified detached separator
        # is physically indistinguishable from a separator fragment. It is
        # outside the digit/sign band and cannot change the crop or value.
        xx=next(i for i in range(L+15,R-15) if i%13==6)
        yy=round(486-12*(xx-(L+R)/2)/w)
        a=im.copy();a[yy,xx:xx+5]=220
        self.assertEqual(confirm(a),{key:600})
        base=crop_box(im,[owner],y,col,neighbors)
        extra=crop_box(a,[owner],y,col,neighbors)
        self.assertTrue(np.array_equal(base[1],extra[1]))


def _glyph(char):
    if char in '0123456789':return _DIGITS[int(char)]
    if char=='-':return _DASH
    if char=='.':return _POINT
    return _LABEL

def _stamp(image,t,cx,cy,ink):
    # 2px integer scale and inter-glyph spacing: exact same boxes and raster
    # bytes on Windows/Linux, including absent ink with a claimed OCR token.
    advances=[8 if c==' ' else 12 for c in t]
    width=sum(advances)-2;left=round(cx-width/2);top=cy-7;x=left
    if ink:
        for c,w in zip(t,advances):
            if c!=' ':
                z=np.array([[ch=='1' for ch in line] for line in _glyph(c)],dtype=bool)
                z=z.repeat(2,0).repeat(2,1)
                image[top:top+14,x:x+10][z]=0
            x+=w
    return [left-1,top-1,left+width+1,top+15]
def fixture(folder, *,adjust=True,wrong_count=False,unknown_adjust=False,missing_lane=False,extra_row=False,duplicate=False,wrong_grand=False):
    image=np.full((H,W),255,np.uint8)
    tokens=[]
    def head(text,x,w):
        return dict(text=text,score=.99,box=[W*(x-w/2),H*.077,W*(x+w/2),H*.083])
    tokens.extend(head(t,x,w) for t,x,w in [
        ('이용일 이용카드',.10,.08),('이용가맹점',.25,.07),('이용금액',.49,.05),
        ('할부/회차 적립/할인율(%)',.58,.13),('예상적립/할인',.69,.07),
        ('결제원금',.78,.05),('결제후잔액 수수료(이자)',.88,.13)])
    tokens.append(dict(text='현대카드',score=.99,box=[W*.08,H*.017,W*.12,H*.023]))
    def text(t,x,y,ink=True,record=True):
        t=str(t);bounds=_stamp(image,t,round(W*x),round(H*y),ink)
        if record:tokens.append(dict(text=t,score=.99,box=bounds))
    rows=[(.13,'2031.01.01 가상카드','가상갑','1000','600'),(.17,'2031.01.02 가상카드','가상갑','1000','600'),
          (.205,'2031.01.03 가상카드','가상취소','-300','-100')]
    if duplicate:rows[1]=(.17,rows[0][1],rows[0][2],rows[0][3],rows[0][4])
    if adjust:rows.insert(1,(.15,'2031.01.01 가상카드','미분류' if unknown_adjust else '가상매장 M포인트 사용',None,None))
    for i,(y,dt,m,orig,principal) in enumerate(rows):
        text(dt,.10,y);text(m,.265,y)
        if orig is not None:text(orig,.49,y,ink=not (missing_lane and i==0))
        if principal is not None:text(principal,.78,y)
    if extra_row:
        # Ink-bearing date row missing in OCR, cannot disappear from inventory.
        for s,x in [('2031.01.05',.10),('1500',.49),('1200',.78)]:
            text(s,x,.19,record=False)
    total=1100
    text('일시불 소계',.12,.235);text('4건' if wrong_count else '3건',.25,.235);text(total,.78,.235)
    if adjust:
        text('청구할인 소계',.12,.255);text('1건',.25,.255)
    text('총합계',.12,.275);text('4건' if wrong_grand else '3건',.25,.275);text(total,.78,.275)
    fn=Path(folder)/'synthetic_a.png';cv2.imencode('.png',image)[1].tofile(fn)
    return {'schema':1,'pages':[dict(page=1,width=W,height=H,tokens=tokens,image_path=str(fn))]}
def read_mock(expected):
    def read(engine,crops):
        if len(crops)!=len(expected):
            return [('',0)]*len(crops)
        return [(s,.99) for s in expected]
    return read
class CompactMoney(unittest.TestCase):
    def run_case(self,expected=None,**kwargs):
        with tempfile.TemporaryDirectory() as td:
            d=fixture(td,**kwargs)
            with patch('ocr_worker.make_engine',return_value=object()),patch('ocr_worker.recognize_crops',side_effect=read_mock(expected or (['1000','600','1000','600','-300','-100','1100']+(['1100'] if kwargs.get('adjust',True) else [])))) as rd:
                r=parse_document(d,'HYUNDAI')
            return r,rd.call_count
    def test_purchase_amounts_independent_and_adjustment_never_zero(self):
        r,n=self.run_case()
        self.assertGreater(n,0,r['errors']);self.assertEqual(len(r['rows']),4)
        self.assertEqual(len(r['physical_pages'][0]['row_ids']),4)
        amounts=[(x['original_amount'],x['billed_principal']) for x in r['rows']]
        self.assertEqual(amounts,[(1000,600),(None,None),(1000,600),(-300,-100)])
        for i,x in enumerate(r['rows']):
            if i==1:
                self.assertIn('original_amount',x['field_issues']);self.assertNotIn('statement_scope',x);continue
            for k in ('original_amount','billed_principal'):
                self.assertNotIn(k,x['field_issues'],(i,k,x['field_issues']));self.assertIn(k,x['confirmed_fields'])
            for k in ('fee','billed_amount','merchant','date','remaining','benefit_amount','cancel'):
                self.assertIn(k,x['field_issues'])
        self.assertTrue(r['errors']) # remains review only
        checks=[x for x in r['checks'] if x.get('statement_scope')]
        self.assertEqual({x['metric'] for x in checks},{'rows','billed_principal'})
        self.assertTrue(all(x['ok'] for x in checks))
        self.assertEqual(next(x['actual'] for x in checks if x['metric']=='rows'),3)
        self.assertEqual(next(x['actual'] for x in checks if x['metric']=='billed_principal'),1100)
    def test_ordinary_repeated_values_never_deduped(self):
        r,n=self.run_case(duplicate=True)
        self.assertEqual(len(r['rows']),4)
        self.assertEqual(r['rows'][0]['original_amount'],r['rows'][2]['original_amount'])
        self.assertNotEqual(r['rows'][0]['physical_row_id'],r['rows'][2]['physical_row_id'])
        self.assertIn('original_amount',r['rows'][0].get('confirmed_fields',[]))
    def test_amounts_with_wrong_count_and_unrecognized_blank_row_not_promoted(self):
        for opts in ({'wrong_count':True},{'unknown_adjust':True},{'extra_row':True},{'wrong_grand':True}):
            r,n=self.run_case(**opts)
            self.assertEqual(len(r['rows']),4)
            self.assertTrue(all('original_amount' in x['field_issues'] and 'billed_principal' in x['field_issues'] for x in r['rows']),opts)
    def test_opposite_signed_or_offsetting_ocr_disagreements_are_not_total_solved(self):
        for values in (['1000','601','1000','599','-300','-100','1100','1100'],
                       ['1000','600','1000','600','-300','-100','1099','1100'],['1000','600','1000','600','-300','-100','1100','1099']):
            r,_=self.run_case(expected=values)
            self.assertTrue(all('original_amount' in x['field_issues'] and 'billed_principal' in x['field_issues'] for x in r['rows']))
    def test_unreadable_original_does_not_erase_other_independently_proven_cells(self):
        r,_=self.run_case(expected=['1000','600','1000','600','300','-100','1100','1100'])
        x=r['rows'][3]
        self.assertIn('original_amount',x['field_issues']) # minus conflict
        self.assertNotIn('billed_principal',x['field_issues'])
        self.assertIn('original_amount',r['rows'][0]['confirmed_fields'])
        r,_=self.run_case(missing_lane=True,expected=['600','1000','600','-300','-100','1100','1100'])
        self.assertIn('original_amount',r['rows'][0]['field_issues'])
        self.assertIn('billed_principal',r['rows'][0]['confirmed_fields'])
        self.assertIn('original_amount',r['rows'][2]['confirmed_fields'])
    def test_plain_purchases_still_require_physical_and_summary_read(self):
        r,n=self.run_case(adjust=False)
        self.assertEqual(len(r['rows']),3);self.assertGreater(n,0)
        self.assertTrue(all('original_amount' not in x['field_issues'] for x in r['rows']))
    def test_optional_recovery_exception_rolls_back_tentative_fields_and_inventory(self):
        with tempfile.TemporaryDirectory() as td:
            d=fixture(td)
            def fail(pg,g,baseline,end,rows,result,reader):
                rows[0]['field_issues'].pop('original_amount')
                rows[0]['physical_row_id']='synthetic-stale'
                result['physical_pages']=[dict(page=1,row_ids=['synthetic-stale'])]
                raise RuntimeError('synthetic incomplete optional pass')
            with patch('hyundai_compact_money.recover',side_effect=fail):
                r=parse_document(d,'HYUNDAI')
            self.assertIn('original_amount',r['rows'][0]['field_issues'])
            self.assertNotIn('physical_row_id',r['rows'][0]);self.assertNotIn('physical_pages',r)
    def test_header_cell_ink_outside_adaptive_bbox_blocks_only_affected_original(self):
        for side in ('leading-minus','trailing-digit','faint-trailing-digit'):
            with self.subTest(side=side),tempfile.TemporaryDirectory() as td:
                d=fixture(td,adjust=False);pg=d['pages'][0];g=header(pg)
                header_cols=lanes(g);narrow=lanes(g,page_tokens(pg),[.13,.17,.205,.235,.275])
                a,b=header_cols['original_amount'];l,r=narrow['original_amount']
                path=pg['image_path'];im=cv2.imdecode(np.fromfile(path,dtype='uint8'),cv2.IMREAD_GRAYSCALE)
                y=round(.13*H)
                if side=='leading-minus':
                    self.assertGreater((l-a)*W,10);x=round(l*W)
                    im[y-1:y+2,x-9:x-2]=0
                else:
                    self.assertGreater((b-r)*W,6);x=round(r*W)+2
                    im[y-5:y+6,x:x+3]=0 if side=='trailing-digit' else 240
                cv2.imencode('.png',im)[1].tofile(path)
                # Both OCRs still claim the positive short token. The raw
                # outer ink must make the first F unproven before a crop read.
                with patch('ocr_worker.make_engine',return_value=object()),patch('ocr_worker.recognize_crops',side_effect=read_mock(['600','1000','600','-300','-100','1100'])):
                    out=parse_document(d,'HYUNDAI')
                self.assertIn('original_amount',out['rows'][0]['field_issues'])
                self.assertNotIn('billed_principal',out['rows'][0]['field_issues'])
                self.assertNotIn('original_amount',out['rows'][1]['field_issues'])
                self.assertNotIn('original_amount',out['rows'][2]['field_issues'])
    def test_adjustment_hidden_ink_in_whole_amount_column_not_blank(self):
        for field in ('original_amount','billed_principal'):
            with self.subTest(field=field),tempfile.TemporaryDirectory() as td:
                d=fixture(td);pg=d['pages'][0];g=header(pg)
                wide=lanes(g);narrow=lanes(g,page_tokens(pg),[.13,.15,.17,.205,.235,.255,.275])
                a,l=wide[field][0],narrow[field][0];self.assertGreater((l-a)*W,10)
                path=pg['image_path'];im=cv2.imdecode(np.fromfile(path,dtype='uint8'),cv2.IMREAD_GRAYSCALE)
                y=round(.15*H);x=round(l*W);im[y-4:y+5,x-9:x-3]=0
                cv2.imencode('.png',im)[1].tofile(path)
                with patch('ocr_worker.make_engine',return_value=object()),patch('ocr_worker.recognize_crops',side_effect=read_mock(['1000','600','1000','600','-300','-100','1100','1100'])):
                    out=parse_document(d,'HYUNDAI')
                self.assertEqual(len(out['rows']),4)
                self.assertTrue(all('original_amount' in x['field_issues'] and 'billed_principal' in x['field_issues'] for x in out['rows']))
    def test_split_source_summary_fragments_need_independent_label_agreement(self):
        for valid in (True,False):
            with self.subTest(valid=valid),tempfile.TemporaryDirectory() as td:
                d=fixture(td);pg=d['pages'][0];tokens=[]
                # Raw source label stays whole and unchanged; detector has
                # split and mistranscribed fragments, or omitted a prefix.
                parts={'일시불 소계':['일','시','블소계'],
                       '청구할인 소계':['할','인소계'],'총합계':['총','합계']}
                for t in pg['tokens']:
                    if t['text'] not in parts:tokens.append(t);continue
                    words=parts[t['text']];l,y0,r,y1=t['box']
                    for i,x in enumerate(words):
                        z=dict(t,text=x,score=.78 if x=='블소계' else .99,
                               box=[l+(r-l)*i/len(words),y0,l+(r-l)*(i+1)/len(words),y1]);tokens.append(z)
                pg['tokens']=tokens
                label_reads=['일시불소계','일시불소계' if valid else '할인소계',
                             '청구할인소계','청구할인소계','총합계','총합계']
                with patch('ocr_worker.make_engine',return_value=object()),patch('ocr_worker.recognize_crops',side_effect=[[(t,.99) for t in label_reads],[(t,.99) for t in ['1000','600','1000','600','-300','-100','1100','1100']]]) as rd:
                    r=parse_document(d,'HYUNDAI')
                self.assertEqual(len(r['rows']),4)
                if valid:
                    self.assertEqual(rd.call_count,2);self.assertEqual(sum('billed_principal' in x.get('confirmed_fields',[]) for x in r['rows']),3)
                else:self.assertTrue(all('billed_principal' in x['field_issues'] for x in r['rows']))
    def test_low_primary_confidence_requires_two_high_agreeing_source_views(self):
        for valid in (True,False):
            with self.subTest(valid=valid),tempfile.TemporaryDirectory() as td:
                d=fixture(td,adjust=False);pg=d['pages'][0]
                t=next(t for t in pg['tokens'] if t['text']=='1000');t['score']=.82
                first=[(t,.99) for t in ['1000','600','1000','600','-300','-100','1100']]
                extra=[('1000',.99),('1000' if valid else '1001',.99)]
                with patch('ocr_worker.make_engine',return_value=object()),patch('ocr_worker.recognize_crops',side_effect=[first,extra]):
                    r=parse_document(d,'HYUNDAI')
                self.assertEqual('original_amount' in r['rows'][0].get('confirmed_fields',[]),valid)
                self.assertIn('billed_principal',r['rows'][0].get('confirmed_fields',[]))
                self.assertIn('original_amount',r['rows'][1].get('confirmed_fields',[]))
    def test_outer_rule_requires_wide_physical_source_and_never_erases_local_stroke(self):
        im=np.full((120,1000),255,np.uint8)
        # Scan rule across independently located neighboring cells, tilted.
        cv2.line(im,(30,44),(970,51),100,2)
        self.assertTrue(_peripheral_region(im,42,54,420,590,25))
        # Same dark stroke limited to one possible amount cannot be treated
        # as a layout rule; original hidden symbol test still runs above.
        im=np.full_like(im,255);cv2.line(im,(430,47),(575,48),100,2)
        self.assertFalse(_peripheral_region(im,42,54,420,590,25))
    def test_inconclusive_grand_retains_only_independently_verified_purchase_scope(self):
        for outcome in ('inconclusive','conflict_first','conflict_retry','primary_mismatch'):
            with self.subTest(outcome=outcome),tempfile.TemporaryDirectory() as td:
                d=fixture(td);pg=d['pages'][0]
                if outcome=='primary_mismatch':
                    grand=next(t for t in pg['tokens'] if t['text']=='1100' and t['box'][1]>H*.26)
                    grand['text']='1101'
                first=[(v,.99) for v in ['1000','600','1000','600','-300','-100','1100']]
                first.append(('1099',.99) if outcome=='conflict_first' else ('?',.60))
                extra=[('1099',.99),('1100',.99)] if outcome=='conflict_retry' else [('?',.60),('?',.60)]
                with patch('ocr_worker.make_engine',return_value=object()),patch('ocr_worker.recognize_crops',side_effect=[first,extra]):
                    r=parse_document(d,'HYUNDAI')
                confirmed=sum('billed_principal' in x.get('confirmed_fields',[]) for x in r['rows'])
                self.assertEqual(confirmed,3 if outcome=='inconclusive' else 0)
                self.assertTrue(r['errors']);self.assertEqual(len(r['rows']),4)
                self.assertIsNone(r['rows'][1]['original_amount']);self.assertIsNone(r['rows'][1]['billed_principal'])
                if outcome=='inconclusive':
                    checks=[c for c in r['checks'] if '총결제원금' in c['name']]
                    self.assertEqual(len(checks),1);self.assertFalse(checks[0]['ok']);self.assertIsNone(checks[0]['actual'])
                    self.assertFalse(checks[0]['printed_control_verified'])
                    self.assertEqual(sum(c.get('metric')=='billed_principal' and c['ok'] for c in r['checks']),1)
    def test_grand_faint_fringe_is_inconclusive_not_a_verified_number(self):
        # Source glyph row spans y=5..35. A few tiny light peripheral spots
        # are not a printed centred minus or a digit-height fragment.
        im=np.full((40,120),255,np.uint8);im[29:32,2:5]=236;im[30:32,110:112]=240
        self.assertTrue(_grand_faint_uncertainty(im,20,100,5,35,30))
        bad=im.copy();bad[12:26,4:7]=240
        self.assertFalse(_grand_faint_uncertainty(bad,20,100,5,35,30))
        bad=im.copy();bad[18:20,2:9]=238
        self.assertFalse(_grand_faint_uncertainty(bad,20,100,5,35,30))
        bad=im.copy();bad[28:31,2:5]=210
        self.assertFalse(_grand_faint_uncertainty(bad,20,100,5,35,30))
    def test_grand_compact_faint_outer_mark_preserves_purchase_but_not_grand(self):
        for valid in (True,False):
            with self.subTest(valid=valid),tempfile.TemporaryDirectory() as td:
                d=fixture(td);pg=d['pages'][0];g=header(pg);ts=page_tokens(pg);all_y=[.13,.15,.17,.205,.235,.255,.275]
                cols=source_cell_lanes(lanes(g),lanes(g,ts,all_y));k='billed_principal';L,R=[round(v*W) for v in cols[k]]
                owner=next(v for v in ts if abs(v['y']-.275)<.002 and v['t']=='1100')
                x=round(owner['x0']*W)-7;self.assertGreater(x,L+1)
                im=cv2.imdecode(np.fromfile(pg['image_path'],dtype='uint8'),cv2.IMREAD_GRAYSCALE);y=round(.275*H)
                if valid:im[y+5:y+7,x:x+2]=236
                else:im[y-5:y+6,x:x+3]=240 # possible missing digit: never a harmless spot
                cv2.imencode('.png',im)[1].tofile(pg['image_path'])
                with patch('ocr_worker.make_engine',return_value=object()),patch('ocr_worker.recognize_crops',side_effect=read_mock(['1000','600','1000','600','-300','-100','1100'])):
                    r=parse_document(d,'HYUNDAI')
                self.assertEqual(sum('billed_principal' in q.get('confirmed_fields',[]) for q in r['rows']),3 if valid else 0)
                if valid:self.assertTrue(any('총결제원금' in c['name'] and not c['ok'] for c in r['checks']))
    def partial_scope_case(self,mode='clear'):
        # Separate discount label and blank row, complete physical inventory,
        # but one principal and both printed monetary rereads are inconclusive.
        with tempfile.TemporaryDirectory() as td:
            d=fixture(td);pg=d['pages'][0]
            if mode in ('subtotal_mismatch','grand_mismatch'):
                controls=[t for t in pg['tokens'] if t['text']=='1100']
                controls[0 if mode=='subtotal_mismatch' else 1]['text']='1101'
            first=[(t,.99) for t in ['1000','600','1000','600','-300','-100','1100','1100']]
            first[3]=('601',.99) if mode=='principal_conflict' else ('?',.60)
            first[6]=('?',.60);first[7]=('?',.60)
            # Every inconclusive independent recrop stays inconclusive.
            extra=[('?',.60)]*(4 if mode=='principal_conflict' else 6)
            with patch('ocr_worker.make_engine',return_value=object()),patch('ocr_worker.recognize_crops',side_effect=[first,extra]):
                return parse_document(d,'HYUNDAI')
    def test_partial_direct_review_fields_need_complete_physical_scope_and_no_conflict(self):
        r=self.partial_scope_case()
        self.assertTrue(r['errors']);self.assertEqual(len(r['rows']),4)
        self.assertEqual(sum('original_amount' in q.get('confirmed_fields',[]) for q in r['rows']),3)
        self.assertEqual(sum('billed_principal' in q.get('confirmed_fields',[]) for q in r['rows']),2)
        self.assertTrue(all('statement_scope' not in q for q in r['rows']))
        self.assertFalse(any(c.get('metric')=='billed_principal' and c['ok'] for c in r['checks']))
        self.assertTrue(all(c['actual'] is None for c in r['checks'] if '금액' in c['name'] or '원금' in c['name']))
        self.assertIsNone(r['rows'][1]['original_amount']);self.assertIsNone(r['rows'][1]['billed_principal'])
        for mode in ('subtotal_mismatch','grand_mismatch','principal_conflict'):
            r=self.partial_scope_case(mode)
            self.assertTrue(all('original_amount' in q['field_issues'] and 'billed_principal' in q['field_issues'] for q in r['rows']),mode)
    def test_partial_direct_does_not_hide_explicit_principal_or_grand_source_stroke(self):
        for field in ('principal','grand'):
            with self.subTest(field=field),tempfile.TemporaryDirectory() as td:
                d=fixture(td);pg=d['pages'][0];g=header(pg);ts=page_tokens(pg);all_y=[.13,.15,.17,.205,.235,.255,.275]
                cols=source_cell_lanes(lanes(g),lanes(g,ts,all_y));L,R=[round(v*W) for v in cols['billed_principal']]
                y=.13 if field=='principal' else .275;val='600' if field=='principal' else '1100'
                owner=next(v for v in ts if abs(v['y']-y)<.002 and v['t']==val)
                x=round(owner['x0']*W)-9;self.assertGreater(x,L+1)
                img=cv2.imdecode(np.fromfile(pg['image_path'],dtype='uint8'),cv2.IMREAD_GRAYSCALE)
                yy=round(y*H);img[yy-1:yy+2,x:x+7]=0 # actual detached, omitted stroke at sign height
                cv2.imencode('.png',img)[1].tofile(pg['image_path'])
                first=['1000','600','1000','600','-300','-100','1100','1100']
                if field=='principal':del first[1]
                else:del first[-1]
                reads=[(t,.99) for t in first]
                if field=='grand':reads[3]=('?',.60) # incomplete group cannot conceal conflicting grand ink
                with patch('ocr_worker.make_engine',return_value=object()),patch('ocr_worker.recognize_crops',side_effect=[reads,[('?',.60),('?',.60)]]):
                    r=parse_document(d,'HYUNDAI')
                self.assertTrue(all('original_amount' in q['field_issues'] and 'billed_principal' in q['field_issues'] for q in r['rows']))
    def test_numeric_and_blank_guards(self):
        for x in ('12 34','O','-','1.23','1,00','12 000','− 10'):
            self.assertIsNone(signed(x),x)
        self.assertEqual(signed('-1,200'),(-1200,'-'))
        raw=np.full((30,100),255,np.uint8);raw[3,6]=220
        self.assertTrue(micro_blank(raw))
        raw[10,20:28]=225
        self.assertFalse(micro_blank(raw))
@unittest.skipUnless(os.environ.get('CARD_OCR_TEST_CORE'),'set actual core exe')
class NativeCore(unittest.TestCase):
    def test_review_keeps_source_proven_F_L_other_money_blank(self):
        r,_=CompactMoney().run_case()
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);source=d/'parsed.json';out=d/'out.xlsx';source.write_text(json.dumps(r,ensure_ascii=False),encoding='utf8')
            q=subprocess.run([os.environ['CARD_OCR_TEST_CORE'],str(source),str(out),'--review'],capture_output=True,encoding='utf8')
            self.assertEqual(q.returncode,2,q.stderr);self.assertFalse(out.exists())
            s=json.loads(q.stdout);self.assertTrue(s['review_saved']);review=Path(s['output'])
            import zipfile,xml.etree.ElementTree as ET
            ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
            with zipfile.ZipFile(review) as z:
                doc=ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
                def num(k):
                    c=doc.find(f".//s:c[@r='{k}']",ns);return c.findtext('s:v',None,ns) if c is not None else None
                self.assertEqual([num(f'F{i}') for i in range(2,6)],['1000',None,'1000','-300'])
                self.assertEqual([num(f'L{i}') for i in range(2,6)],['600',None,'600','-100'])
                self.assertTrue(all(num(f'{col}{i}') is None for col in ('M','N') for i in range(2,6)))
            self.assertEqual(s['original_amount_total'],1700);self.assertEqual(s['billed_principal_total'],1100)
    def test_partial_source_review_xlsx_preserves_only_independent_cells(self):
        r=CompactMoney().partial_scope_case()
        import zipfile,xml.etree.ElementTree as ET
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);source=d/'partial.json';out=d/'out.xlsx';source.write_text(json.dumps(r,ensure_ascii=False),encoding='utf8')
            q=subprocess.run([os.environ['CARD_OCR_TEST_CORE'],str(source),str(out),'--review'],capture_output=True,encoding='utf8')
            self.assertEqual(q.returncode,2);self.assertFalse(out.exists())
            result=json.loads(q.stdout);self.assertTrue(result['review_saved'])
            ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
            with zipfile.ZipFile(Path(result['output'])) as z:
                doc=ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
                def num(k):
                    c=doc.find(f".//s:c[@r='{k}']",ns);return c.findtext('s:v',None,ns) if c is not None else None
                self.assertEqual([num(f'F{i}') for i in range(2,6)],['1000',None,'1000','-300'])
                self.assertEqual([num(f'L{i}') for i in range(2,6)],['600',None,None,'-100'])
            self.assertTrue(any(v.get('field')=='scope' for v in result.get('review_source_items',[])))
    def test_drop_worker_publishes_only_review_preserves_existing_files(self):
        import shutil
        import drop_app
        r,_=CompactMoney().run_case()
        with tempfile.TemporaryDirectory() as td:
            d=Path(td).resolve();src=d/'가상 현대 명세서.pdf';shutil.copyfile(drop_app.BASE/'synthetic'/'synthetic_ok.pdf',src)
            before=src.read_bytes();normal=d/(src.stem+'_변환.xlsx');review=drop_app.expected_review(normal)
            normal.write_bytes(b'KEEP_NORMAL');review.write_bytes(b'KEEP_REVIEW')
            common=['--issuer','auto','--review']
            self.assertEqual(drop_app.conversion_args(src,normal,strict_trial=True)[4:],common)
            expected=common+(['--local-pdf','--ask-year'] if sys.platform=='win32' else [])
            def adapter(args,notify):
                self.assertEqual(args[4:],expected)
                self.assertEqual(Path(args[2]).read_bytes(),before)
                source_hash=hashlib.sha256(before).hexdigest()
                out=Path(args[3]);p=out.parent/'synthetic.json';p.write_text(json.dumps(r,ensure_ascii=False),encoding='utf8')
                q=subprocess.run([os.environ['CARD_OCR_TEST_CORE'],str(p),str(out),'--review'],capture_output=True,encoding='utf8')
                summary=json.loads(q.stdout)
                # The mocked CLI substitutes only parsing/OCR with synthetic
                # data. A real local CLI binds its summary to the input hash.
                if sys.platform=='win32':summary['source_pdf_sha256']=source_hash
                return q.returncode,summary
            with patch.object(drop_app,'run_cli',side_effect=adapter):
                path,needs_review,rows,status=drop_app.convert_selected(src)
            self.assertTrue(needs_review);self.assertEqual(rows,4);self.assertEqual(status,'검토필요 저장')
            self.assertTrue(path.name.endswith('(2)_검토필요.xlsx'));self.assertEqual(src.read_bytes(),before)
            self.assertEqual(normal.read_bytes(),b'KEEP_NORMAL');self.assertEqual(review.read_bytes(),b'KEEP_REVIEW')
            self.assertFalse(list(d.glob('.cardocr-*')))
if __name__=='__main__':unittest.main(verbosity=2)
