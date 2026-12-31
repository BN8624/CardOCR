"""Synthetic raster-only crop geometry tests; no production scans."""
import unittest, tempfile
from pathlib import Path
from unittest.mock import patch

class RefineTest(unittest.TestCase):
    def test_monetary_crops_keep_signed_pixels(self):
        import cv2, numpy as np
        from nh_refine import measure
        h,w=1400,1000
        img=np.full((h,w),255,dtype=np.uint8)
        bounds=[.047,.104,.364,.463,.547,.584,.685,.746,.802,.850,.95]
        y=.25; cy=round(y*h)
        for k,value in [(0,'03/11'),(1,'TEST'),(2,'-120'),(5,'-30'),(6,'0')]:
            cv2.putText(img,value,(round((bounds[k]+.002)*w),cy+4),cv2.FONT_HERSHEY_SIMPLEX,.35,0,1,cv2.LINE_AA)
        seen=[]
        def reader(engine,crops):
            seen.extend(crops)
            return [('0',.99) for _ in crops]
        with tempfile.TemporaryDirectory() as td:
            path=str(Path(td)/'synthetic.png');cv2.imwrite(path,img)
            # Match the parser contract: the fee text and its primary OCR
            # box come from the synthetic printed 0, not an inferred value.
            x=round((bounds[6]+.002)*w)
            pg=dict(image_path=path,height=h,width=w,
                    tokens=[dict(text='0',score=.99,box=[x,cy-7,x+12,cy+6])])
            info=[(y,dict(y=y,left=.047),dict(merchant='TEST',fee='0'))]
            with patch('ocr_worker.recognize_crops',reader):
                result=measure(pg,info,bounds,.1,.4,None)
            self.assertTrue(all(k in result['readings'][0] for k in ('original','principal','fee')))
            self.assertGreaterEqual(len(seen),3)
            self.assertTrue(all(np.min(x)<100 for x in seen))
if __name__=='__main__':unittest.main()
