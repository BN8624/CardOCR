"""Synthetic geometry-only tests for bounded Samsung scan deskew.

OCR token boxes are transformed with their pixels; these tests do not
measure OCR recognition on real documents.
"""
import unittest
import cv2
import numpy as np
from samsung_anchor_grid import discover, discover_cancel
from test_samsung_anchor_grid import canvas


def rotated(angle, missing_principal=False):
    page, image = canvas(("normal", "inst"), (3, 3), True)
    if missing_principal:
        image[122:140, 550:650] = 255
    h, w = image.shape
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1)
    image = cv2.warpAffine(image, matrix, (w, h), borderValue=255)
    for token in page["tokens"]:
        a, b, c, d = token["box"]
        corners = np.array([[a,b,1], [c,b,1], [a,d,1], [c,d,1]]) @ matrix.T
        token["box"] = [corners[:,0].min(), corners[:,1].min(),
                        corners[:,0].max(), corners[:,1].max()]
    return page, image


class DeskewRange(unittest.TestCase):
    def test_supported_both_skew_signs_preserve_physical_inventory(self):
        for angle in (-2.5, -2, -1.5, 0, .5, 1.5, 2, 2.5, 3):
            with self.subTest(angle=angle):
                page, image = rotated(angle)
                layout = discover(page, image)
                self.assertEqual(layout["diagnostics"]["row_count"], 6)
                self.assertFalse(layout["diagnostics"]["anchor_ambiguous"])
                cancel = discover_cancel(layout)
                self.assertTrue(cancel["verified"])
                self.assertEqual(len(cancel["rows"]), 2)

    def test_outside_range_is_not_silently_approved(self):
        for angle in (4, -4):
            with self.subTest(angle=angle):
                page, image = rotated(angle)
                with self.assertRaises(ValueError):
                    discover(page, image)

    def test_negative_skew_header_cannot_be_fabricated(self):
        page, image = rotated(-2.5)
        page["tokens"] = [t for t in page["tokens"]
                          if t["text"] != "원금"]
        with self.assertRaises(ValueError):
            discover(page, image)

    def test_missing_principal_band_still_detected_at_extended_skew(self):
        # Remove a physical principal band before rotation, keeping its date.
        for angle in (-2.5, 2.5):
            with self.subTest(angle=angle):
                page, image = rotated(angle, missing_principal=True)
                try:
                    layout=discover(page,image)
                except ValueError:
                    continue
                self.assertTrue(layout["diagnostics"]["anchor_ambiguous"])



if __name__ == "__main__":
    unittest.main()
