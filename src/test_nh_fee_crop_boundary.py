"""Synthetic NH fee aperture: source geometry, not invented monetary values."""
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
import numpy as np
import cv2
from nh_refine import _fee_aperture,_review_fee_crop,measure

B=[.047,.104,.364,.463,.547,.584,.685,.746,.802,.850,.95]
W,H=2480,39
LO,HI=round((B[6]+.001)*W),round((B[7]-.001)*W)

def blank():return np.full((H,W),255,np.uint8)
def box(x0,x1,text='0',y0=4,y1=34):return (x0,y0,x1,y1,text)
def aperture(im,boxes,text='0'):
    return _fee_aperture(im,0,19.5,B,text,boxes,2)

def circle(im,right):cv2.ellipse(im,(right-9,19),(8,12),0,0,360,0,2)

class NHFeeAperture(unittest.TestCase):
    def test_complete_existing_aperture_unchanged(self):
        im=blank();circle(im,HI-8);v,changed=aperture(im,[box(HI-27,HI-7)])
        self.assertFalse(changed);np.testing.assert_array_equal(v,im[:,LO:HI])
    def test_right_clipped_glyph_keeps_raw_pixels(self):
        for offset in (5,7,12):
            with self.subTest(offset=offset):
                im=blank();circle(im,HI+offset);im[19,HI+offset+1]=253
                im[8:30,HI+30:HI+38]=0
                v,changed=aperture(im,[box(HI-17,HI+offset+2),box(HI+30,HI+38,'neighbor')]);self.assertTrue(changed)
                self.assertGreater(v.shape[1],HI-LO)
                self.assertEqual(int((v<255).sum()),int((im[:,:HI+29]<255).sum()))
                self.assertEqual(int((v<165).sum()),int((im[:,:HI+29]<165).sum()))
    def test_left_clipped_detached_minus_retained(self):
        im=blank();im[18:20,LO-7:LO+1]=0;circle(im,LO+23)
        v,changed=aperture(im,[box(LO-8,LO+24,'-0')],'-0');self.assertTrue(changed);self.assertEqual(int((v<255).sum()),int((im<255).sum()))
    def test_actual_blank_never_borrows_neighbor(self):
        im=blank();circle(im,HI+30)
        self.assertIsNone(aperture(im,[box(HI+12,HI+31,'0')],''))
    def test_blank_aperture_with_misplaced_primary_box_no_recovery(self):
        im=blank();im[9:31,HI+1:HI+9]=0
        # Bogus box center is within nominal fee lane, but all raw ink is in
        # the neighboring region. It must not become independently read 0.
        self.assertIsNone(aperture(im,[box(HI-10,HI+9)]))
    def test_no_anchor_no_expansion(self):
        im=blank();circle(im,HI+7)
        self.assertIsNone(aperture(im,[]))
    def test_token_text_mismatch_no_expansion(self):
        im=blank();circle(im,HI+7)
        self.assertIsNone(aperture(im,[box(HI-11,HI+8,'8')],'0'))
    def test_adjacent_box_or_no_white_gap_veto(self):
        im=blank();circle(im,HI+7);im[10:31,HI+6:HI+46]=0
        self.assertIsNone(aperture(im,[box(HI-11,HI+8),box(HI+12,HI+46,'x')]))
        self.assertIsNone(aperture(im,[box(HI-11,HI+8)]))
    def test_faint_contiguous_stroke_not_cut_for_whitespace(self):
        im=blank();circle(im,HI+7);im[19,HI+7:HI+31]=254
        v,changed=aperture(im,[box(HI-11,HI+8)]);self.assertTrue(changed)
        self.assertEqual(int((v<255).sum()),int((im<255).sum()))
    def test_box_vertical_clipping_unverified(self):
        im=blank();circle(im,HI+7)
        self.assertIsNone(aperture(im,[box(HI-11,HI+8,y0=-10)]))
    def test_real_measure_passes_whole_source_to_independent_reader(self):
        # Measure receives real synthetic file pixels and primary token boxes;
        # only the model call is stubbed, so source cropping is exercised.
        height=3505;cy=.35;center=round(cy*height)
        im=np.full((height,W),255,np.uint8);row=blank();circle(row,HI+7)
        a=round((cy-.0055)*height);b=round((cy+.0055)*height)
        im[a:b]=row[:b-a]
        ink=int((im<255).sum());calls=[]
        def rec(engine,crops):
            for crop in crops:
                self.assertEqual(int((crop[:,:,0]<255).sum()),ink)
                calls.append(crop.shape)
            return [('0',.99)]*len(crops)
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'synthetic.png';self.assertTrue(cv2.imwrite(str(path),im))
            pg=dict(image_path=str(path),width=W,height=height,tokens=[dict(text='0',box=[HI-12,a+4,HI+8,a+34])])
            rows=[(cy,None,dict(merchant='',fee='0')),(.45,None,dict(merchant='',fee=''))]
            with patch('ocr_worker.recognize_crops',side_effect=rec):
                result=measure(pg,rows,B,.1,.9,object())
            self.assertEqual(result['readings'][0]['fee'],('0',.99));self.assertNotIn('fee',result['readings'][1]);self.assertEqual(len(calls),1)

    def test_oversized_detector_box_is_not_actual_vertical_clipping(self):
        src=np.full((90,W),255,np.uint8);circle(src[20:59],HI+7)
        own=box(HI-12,HI+8,y0=12,y1=67)
        v,changed=_fee_aperture(src[20:59],20,39.5,B,'0',[own],2,source=src,physical_window=(8,75))
        self.assertTrue(changed);self.assertEqual(int((v<255).sum()),int((src<255).sum()))
    def test_connected_actual_vertical_stroke_retained(self):
        src=np.full((90,W),255,np.uint8);cv2.ellipse(src,(HI-1,50),(8,12),0,0,360,0,2)
        own=box(HI-12,HI+9,y0=32,y1=69)
        v,changed=_fee_aperture(src[20:59],20,39.5,B,'0',[own],2,source=src,physical_window=(8,75))
        self.assertTrue(changed);self.assertEqual(int((v<255).sum()),int((src<255).sum()))
    def test_vertical_component_meets_adjacent_row_limit_veto(self):
        src=np.full((90,W),255,np.uint8);cv2.ellipse(src,(HI-1,50),(8,12),0,0,360,0,2)
        own=box(HI-12,HI+9,y0=32,y1=69)
        self.assertIsNone(_fee_aperture(src[20:59],20,39.5,B,'0',[own],2,source=src,physical_window=(8,62)))
    def test_neighbor_box_white_padding_not_a_neighbor_glyph(self):
        im=blank();circle(im,HI+7);im[8:30,HI+31:HI+39]=0
        # Neighbor detector padding overlaps the fee cut; actual pixels do not.
        v,changed=aperture(im,[box(HI-12,HI+8),box(HI+3,HI+58,'neighbor')]);self.assertTrue(changed)
        self.assertEqual(int((v<165).sum()),int((im[:,:HI+30]<165).sum()))
    def test_shifted_new_layout_holdout_preserves_signed_source(self):
        for width,shift,value in [(1680,.012,'-47'),(3000,-.015,'527'),(1920,.010,'0')]:
            with self.subTest(width=width,shift=shift,value=value):
                b=[x+shift for x in B];hi=round((b[7]-.001)*width);lo=round((b[6]+.001)*width)
                im=np.full((52,width),255,np.uint8);font=cv2.FONT_HERSHEY_SIMPLEX;sz,_=cv2.getTextSize(value,font,.9,2)
                right=hi+4;left=right-sz[0];cv2.putText(im,value,(left,37),font,.9,0,2,cv2.LINE_8)
                neighbor=int(hi+max(15,width*.012));im[12:37,neighbor:neighbor+7]=0
                own=(left-1,9,right+2,40,value);other=(neighbor-1,9,neighbor+9,40,'neighbor')
                v,changed=_fee_aperture(im,0,26,b,value,[own,other],2)
                self.assertTrue(changed);self.assertEqual(int((v<165).sum()),int((im[:,:neighbor-1]<165).sum()))

    def test_blank_with_primary_claim_not_promoted(self):
        im=blank();v,changed=aperture(im,[box(HI-27,HI-7)])
        self.assertFalse(changed);self.assertFalse((v<165).any())

class NHReviewFeeCandidate(unittest.TestCase):
    def test_candidate_crop_preserves_faint_minus_and_rejects_boundaries(self):
        im=blank();circle(im,HI-20);im[19,LO+10:LO+20]=254
        v=_review_fee_crop(im,B,(0,H),[],2)
        self.assertIsNotNone(v);self.assertEqual(int((v<255).sum()),int((im<255).sum()))
        self.assertIsNone(_review_fee_crop(blank(),B,(0,H),[],2))
        self.assertIsNone(_review_fee_crop(im,B,(0,H),[box(HI-10,HI+10)],2))
        im[0,LO+20]=254
        self.assertIsNone(_review_fee_crop(im,B,(0,H),[],2))

    def test_ocr_candidate_separate_from_normal_read(self):
        h=3505;cy=.35;center=round(h*cy)
        im=np.full((h,W),255,np.uint8)
        cv2.ellipse(im,(HI-20,center),(8,12),0,0,360,0,2)
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'synthetic.png';self.assertTrue(cv2.imwrite(str(path),im))
            pg=dict(image_path=str(path),width=W,height=h,tokens=[])
            rows=[(cy,None,dict(merchant='',fee='')),(cy+.02,None,dict(merchant='',fee=''))]
            with patch('ocr_worker.recognize_crops',side_effect=lambda e,c:[('0',.99)]*len(c)):
                rr=measure(pg,rows,B,.1,.9,object())['readings']
            self.assertNotIn('fee',rr[0]);self.assertEqual(rr[0]['fee_review_candidate'],('0',.99))
            self.assertNotIn('fee_review_candidate',rr[1])
            from pipeline_errors import OCRFatalError
            def fail_candidate(engine,crops):
                if crops:raise OCRFatalError('candidate recognition protocol failure')
                return []
            with patch('ocr_worker.recognize_crops',side_effect=fail_candidate):
                with self.assertRaises(OCRFatalError):
                    measure(pg,rows,B,.1,.9,object())
            with patch('ocr_worker.recognize_crops',side_effect=lambda e,c:[('0',.5)]*len(c)):
                rr=measure(pg,rows,B,.1,.9,object())['readings']
            self.assertNotIn('fee_review_candidate',rr[0])

if __name__=='__main__':unittest.main()
