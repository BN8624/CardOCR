"""Synthetic regression for independent cell OCR agreement."""
import unittest
from card_table import field,amount,won_amount,start
class Agreement(unittest.TestCase):
    def test_equal(self):
        r=start('KB','synthetic')
        self.assertEqual(field(r,['1,200',.99,'1200',.95],'금액',required=True),1200)
        self.assertFalse(r['errors'])
    def test_unreadable_not_zero(self):
        r=start('KB','synthetic')
        field(r,['1,200',.99,'1,2O0',.95],'금액',required=True)
        self.assertTrue(r['errors'])
    def test_conflict_even_if_low_score(self):
        r=start('KB','synthetic')
        field(r,['1200',.99,'1201',.52],'금액',required=True)
        self.assertTrue(r['errors'])
    def test_missing_raster_crop(self):
        r=start('KB','synthetic')
        self.assertIsNone(field(r,['1200',.99,'',-1.],'금액',required=True))
        self.assertTrue(r['errors'])
    def test_signed_not_equated(self):
        r=start('KB','synthetic')
        field(r,['-1200',.99,'1200',.99],'금액',required=True)
        self.assertTrue(r['errors'])
    def test_separate_numeric_boxes_not_concatenated(self):
        self.assertIsNone(amount('1200 5'))
        self.assertIsNone(amount('1 2'))
        self.assertEqual(amount('1, 200'),1200)
        self.assertEqual(amount('- 1,200'),-1200)
        r=start('SHINHAN','synthetic')
        self.assertIsNone(field(r,['1200 5',.99,'1200 5',.99],'money',required=True))
        self.assertTrue(r['errors'])
    def test_explicit_krw_markers_preserve_amount_and_sign(self):
        won=chr(0x20a9)
        suffix=chr(0xc6d0)
        self.assertEqual(won_amount(won+' 1,200'),1200)
        self.assertEqual(won_amount('1,200 '+suffix),1200)
        self.assertEqual(won_amount('-'+won+'1,200'),-1200)
        self.assertEqual(won_amount(won+'-1,200'),-1200)
        r=start('SHINHAN','synthetic')
        self.assertEqual(field(r,[won+'1,200',.99,'1,200'+suffix,.95],'money',won_amount,required=True),1200)
        self.assertFalse(r['errors'])
    def test_krw_marker_never_repairs_bad_digits_or_other_currency(self):
        won=chr(0x20a9)
        suffix=chr(0xc6d0)
        for raw in (won+'1 200',won+'1O0',won+'1,20',won+'1200'+suffix,
                    '12'+won+'00',won+won+'1200','$1200',won+'--1200'):
            self.assertIsNone(won_amount(raw),raw)
        r=start('KB','synthetic')
        field(r,[won+'1,200',.99,'-1,200'+suffix,.95],'money',won_amount,required=True)
        self.assertTrue(r['errors'])
        r=start('KB','synthetic')
        field(r,[won+'1,200',.99,'',-1.],'money',won_amount,required=True)
        self.assertTrue(r['errors'])
    def test_nonmoney_currency_markers_rejected(self):
        won=chr(0x20a9)
        self.assertIsNone(amount(won+'1200'))
        self.assertIsNone(amount('1200'+chr(0xc6d0)))
        r=start('KB','synthetic')
        field(r,[won+'1200',.99,won+'1200',.99],'points',required=True)
        self.assertTrue(r['errors'])
    def test_optional_blank(self):
        r=start('KB','synthetic')
        self.assertIsNone(field(r,['',0.,'',-1.],'수수료'))
        self.assertFalse(r['errors'])
if __name__=='__main__':unittest.main()
