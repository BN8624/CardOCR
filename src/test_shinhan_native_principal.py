"""Synthetic tests for retry eligibility, never using statement contents."""
import unittest
from shinhan_parser import _principal_retry_candidate

class NativePrincipal(unittest.TestCase):
    def test_low_quality_exact(self):
        self.assertEqual(_principal_retry_candidate(['836',.53,'836',.99]),836)
    def test_one_digit_lost_invalid_group(self):
        self.assertEqual(_principal_retry_candidate(['4,23',.95,'4,293',.93]),4293)
    def test_conflicts_are_never_replaced(self):
        for c in (['4,123',.95,'4,293',.96],['4,23',.9,'4,987',.98],
                  ['-4,23',.9,'4,293',.99],['4,23',.9,'-4,293',.99],
                  ['4O23',.9,'4,293',.99],['4,23',.9,'4,293',.45],
                  ['4,23',float('nan'),'4,293',.99],['',0,'4,293',.99]):
            self.assertIsNone(_principal_retry_candidate(c),c)
    def test_existing_confirmed_unchanged(self):
        self.assertIsNone(_principal_retry_candidate(['836',.99,'836',.99]))
class NativeRaster(unittest.TestCase):
    def test_native_binding_and_conflict(self):
        import tempfile,io
        from pathlib import Path
        from types import SimpleNamespace
        from PIL import Image,ImageDraw
        import cv2,numpy as np,pypdfium2 as pdf
        from shinhan_parser import _recover_principal_native
        with tempfile.TemporaryDirectory() as td:
            im=Image.new('RGB',(600,900),'white');draw=ImageDraw.Draw(im)
            draw.rectangle((303,441,309,458),fill='black')
            draw.rectangle((316,441,323,458),fill='black')
            b=io.BytesIO();im.save(b,format='PDF',resolution=300.)
            docbytes=b.getvalue()
            with pdf.PdfDocument(docbytes) as d:
                pg=d[0];bmp=pg.render(scale=300/72);image=bmp.to_pil().convert('RGB').copy();bmp.close();pg.close()
            path=Path(td)/'page.png';image.save(path)
            gray=cv2.imdecode(np.fromfile(path,dtype=np.uint8),cv2.IMREAD_GRAYSCALE)
            # Use a row window large enough for all ink and its margin.
            # Narrower crop must fail before the reader is invoked.
            y=.5; col=(.49,.56)
            tab=SimpleNamespace(img=gray,cv=cv2,np=np,deskew_angle=0,w=gray.shape[1],h=gray.shape[0],_sh_source_image_path=str(path))
            d={'_source_pdf_bytes':docbytes,'dpi':300,'pages':[{}]};p={'page':1}
            self.assertIsNone(_recover_principal_native(d,p,tab,y,col,['42',.6,'42',.99],[y],lambda _:self.fail('clipped source read')))
            # Corrupted source file must be rejected, even with high-confidence fabricated reader.
            altered=Image.new('RGB',image.size,'white');altered.save(path)
            self.assertIsNone(_recover_principal_native(d,p,tab,y,col,['42',.6,'42',.99],[y],lambda _:self.fail('mismatched source read')))
if __name__=='__main__':unittest.main()
