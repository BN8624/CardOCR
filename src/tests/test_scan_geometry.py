import tempfile, unittest
from pathlib import Path
from PIL import Image,ImageDraw
import pypdfium2 as pdf
from scan_geometry import scan_metadata,native_page_image,crop_normalized

class GeometryTests(unittest.TestCase):
    def test_native_and_rotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'synthetic.pdf'
            im=Image.new('RGB',(2400,1200),'white'); ImageDraw.Draw(im).rectangle((123,234,345,456),fill='black')
            im.save(f,resolution=600,quality=100)
            doc=pdf.PdfDocument(f)
            pg=doc[0]
            try:
                m=scan_metadata(pg)
                self.assertEqual(m['image_count'],1)
                self.assertAlmostEqual(m['images'][0]['dpi_x'],600)
                native=native_page_image(pg)
                self.assertIsNotNone(native)
                self.assertEqual(crop_normalized(native,(0,0,.25,.25)).size,(600,300))
                pg.set_rotation(90)
                self.assertIsNone(native_page_image(pg))
            finally: pg.close();doc.close()
    def test_multiple_and_partial_images_rejected(self):
        d=pdf.PdfDocument.new()
        pg=d.new_page(100,100)
        bm=pdf.PdfBitmap.from_pil(Image.new('RGB',(200,200),'white'))
        try:
            a=pdf.PdfImage.new(d);a.set_bitmap(bm)
            a.set_matrix(pdf.PdfMatrix().scale(100,100));pg.insert_obj(a)
            b=pdf.PdfImage.new(d);b.set_bitmap(bm)
            b.set_matrix(pdf.PdfMatrix().scale(25,25).translate(10,10));pg.insert_obj(b)
            pg.gen_content()
            self.assertEqual(scan_metadata(pg)['image_count'],2)
            self.assertIsNone(native_page_image(pg))
        finally:bm.close();pg.close();d.close()
    def test_invalid_roi(self):
        with self.assertRaises(ValueError):crop_normalized(Image.new('RGB',(100,100)),(.5,0,.2,1))

if __name__=="__main__":unittest.main()
