"""The ordinary result image should not show rejected background noise."""
import unittest
from pathlib import Path
import tempfile
import cv2
import numpy as np
from particle_counter import analyze


class ResultPresentationTests(unittest.TestCase):
    def test_result_highlights_grains_and_overlap_without_rejected_noise(self):
        image = np.zeros((360, 520, 3), np.uint8)
        for x in (60, 180, 300, 420):
            cv2.ellipse(image, (x, 40), (28, 9), 0, 0, 360, (220,) * 3, -1)
        for row in range(6):
            for column in range(5):
                cv2.ellipse(image, (100 + 44 * column, 110 + 16 * row),
                            (28, 9), 0, 0, 360, (220,) * 3, -1)
        image[310:313, 30:33] = 220
        original = image.copy()
        result = analyze(image)
        self.assertTrue(np.array_equal(image, original))
        self.assertIn('result_overlay', result)
        preview = result['result_overlay']
        self.assertEqual(preview.shape, image.shape)
        self.assertTrue(np.any(np.all(preview == (0, 255, 0), axis=2)))
        self.assertTrue(np.any(np.all(preview == (0, 255, 255), axis=2)))
        self.assertFalse(np.any(np.all(preview == (0, 0, 255), axis=2)))
        self.assertTrue(np.array_equal(preview[300:325, :60], image[300:325, :60]))
        from particle_counter import save_result
        with tempfile.TemporaryDirectory() as directory:
            save_result(result, 'sample.png', directory)
            exported = cv2.imread(str(Path(directory) / 'overlay.png'))
            assert exported is not None
            self.assertTrue(np.array_equal(exported, preview))


if __name__ == '__main__':
    unittest.main()
