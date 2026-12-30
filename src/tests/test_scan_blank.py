import unittest,tempfile
from pathlib import Path
from PIL import Image,ImageDraw
import pypdfium2 as pdf
import pypdfium2.raw as raw
from scan_geometry import verify_native_blank_roi,scan_metadata
ROI=(.2,.2,.6,.6)
def geom(page):
    return dict(rotation=0,deskew_degrees=0,crop=(0,0,0,0),page_bbox=page.get_bbox())
def make(color=None,multi=False,alpha=False):
    d=pdf.PdfDocument.new();pg=d.new_page(288,143.9)
    im=Image.new('RGBA' if alpha else 'RGB',(2400,1200),'white')
    if color is not None:ImageDraw.Draw(im).rectangle((600,400,700,500),fill=color)
    bm=pdf.PdfBitmap.from_pil(im);obj=pdf.PdfImage.new(d);obj.set_bitmap(bm)
    obj.set_matrix(pdf.PdfMatrix().scale(288,143.9));pg.insert_obj(obj)
    if multi:
        obj2=pdf.PdfImage.new(d);obj2.set_bitmap(bm);obj2.set_matrix(pdf.PdfMatrix().scale(20,20));pg.insert_obj(obj2)
    pg.gen_content();bm.close()
    return d,pg
class BlankTests(unittest.TestCase):
    def check(self,expect,**kw):
        d,p=make(**kw)
        try:self.assertEqual(verify_native_blank_roi(p,ROI,geom(p)),expect)
        finally:p.close();d.close()
    def test_anisotropic_blank(self):
        d,p=make()
        try:
            m=scan_metadata(p)['images'][0]
            self.assertGreater(abs(m['dpi_x']-m['dpi_y']),0.1)
            self.assertTrue(verify_native_blank_roi(p,ROI,geom(p)))
        finally:p.close();d.close()
    def test_black_date(self):self.check(False,color='black')
    def test_coordinate_mapping(self):
        d,p=make(color='black')
        try:
            self.assertFalse(verify_native_blank_roi(p,(.24,.32,.30,.43),geom(p)))
            self.assertTrue(verify_native_blank_roi(p,(.70,.70,.90,.90),geom(p)))
        finally:p.close();d.close()
    def test_partial_bbox(self):
        d,p=make()
        try:
            obj=list(p.get_objects())[0]
            obj.set_matrix(pdf.PdfMatrix().scale(250,143.9));p.gen_content()
            self.assertFalse(verify_native_blank_roi(p,ROI,geom(p)))
        finally:p.close();d.close()
    def test_faint_ink(self):self.check(False,color=(254,254,254))
    def test_multiple(self):self.check(False,multi=True)
    def test_alpha_mask(self):self.check(False,alpha=True,color=(255,255,255,0))
    def test_rotation_geometry_bbox(self):
        d,p=make()
        try:
            g=geom(p);g['deskew_degrees']=.01;self.assertFalse(verify_native_blank_roi(p,ROI,g))
            g=geom(p);g['page_bbox']=(1,0,288,143.9);self.assertFalse(verify_native_blank_roi(p,ROI,g))
            g=geom(p);p.set_rotation(90);self.assertFalse(verify_native_blank_roi(p,ROI,g))
        finally:p.close();d.close()
    def test_clipped(self):
        d,p=make()
        try:
            clip=raw.FPDF_CreateClipPath(0,0,50,50);raw.FPDFPage_InsertClipPath(p.raw,clip);raw.FPDF_DestroyClipPath(clip)
            # Clip insertion directly edits page content; regenerate would discard it.
            with tempfile.TemporaryDirectory() as t:
                f=Path(t)/'synthetic.pdf';d.save(f);other=pdf.PdfDocument(f);pg=other[0]
                try:self.assertFalse(verify_native_blank_roi(pg,ROI,geom(pg)))
                finally:pg.close();other.close()
        finally:p.close();d.close()
if __name__=='__main__':unittest.main()
