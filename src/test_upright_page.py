import unittest
from types import SimpleNamespace

import numpy as np

import ocr_worker as W


class UprightTests(unittest.TestCase):
    @staticmethod
    def result(tall, score):
        box = np.array([[0, 0], [10, 0], [10, 60], [0, 60]] if tall else [[0, 0], [60, 0], [60, 10], [0, 10]])
        return SimpleNamespace(txts=["가상글자"] * 15, boxes=np.array([box] * 15), scores=[score] * 15)

    def test_sideways_page_is_turned_to_the_legible_side(self):
        image = np.zeros((40, 80, 3), np.uint8)
        image[0, 0] = 9
        first, good, bad = self.result(True, .85), self.result(False, .99), self.result(False, .5)
        self.assertTrue(W.sideways(first))
        self.assertFalse(W.sideways(good))
        turned, result = W.turn_upright(lambda im: good if im[-1, 0, 0] == 9 else bad, image, first)
        self.assertIs(result, good)
        self.assertEqual(turned.shape[:2], (80, 40))

    def test_unhelpful_turns_keep_the_original(self):
        image, first = np.zeros((40, 80, 3), np.uint8), self.result(True, .85)
        turned, result = W.turn_upright(lambda im: self.result(True, .99), image, first)
        self.assertIs(turned, image)
        self.assertIs(result, first)


if __name__ == "__main__":
    unittest.main()
