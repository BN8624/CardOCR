"""Printed row-rule witnesses must never excuse clipped numeric strokes."""
import unittest
import numpy as np
from samsung_grid import printed_horizontal_rule

class PrintedHorizontalRuleTest(unittest.TestCase):
    bounds=(150,20,250,60)
    def setUp(self):
        self.im=np.full((80,500),255,np.uint8)
    def test_both_flanks_and_border(self):
        self.im[20,100:300]=130
        self.assertTrue(printed_horizontal_rule(self.im,self.bounds,0,1))
    def test_bottom_border(self):
        self.im[59,100:300]=150
        self.assertTrue(printed_horizontal_rule(self.im,self.bounds,39,1))
    def test_clipped_minus_not_a_rule(self):
        self.im[20,150:163]=20
        self.assertFalse(printed_horizontal_rule(self.im,self.bounds,0,1))
    def test_one_flank_missing(self):
        self.im[20,150:300]=30
        self.assertFalse(printed_horizontal_rule(self.im,self.bounds,0,1))
    def test_interior_line_not_excused(self):
        self.im[25,100:300]=20
        self.assertFalse(printed_horizontal_rule(self.im,self.bounds,5,1))
    def test_vertical_digit_touch_not_excused(self):
        self.im[20,100:300]=30
        self.im[20:32,249]=20
        self.assertFalse(printed_horizontal_rule(self.im,self.bounds,0,12))
    def test_border_outside_source(self):
        self.assertFalse(printed_horizontal_rule(self.im,(0,20,100,60),0,1))
    def test_blank_not_a_rule(self):
        self.assertFalse(printed_horizontal_rule(self.im,self.bounds,0,1))

if __name__=='__main__':unittest.main()
