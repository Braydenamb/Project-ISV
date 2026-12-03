"""Seeded synthetic evidence, not physical accuracy validation."""
import unittest
from unittest.mock import patch
import cv2
import numpy as np
from particle_counter import _robust_gray, analyze


class RefinementTests(unittest.TestCase):
    def test_background_estimation_is_bounded_but_output_is_full_resolution(self):
        image = np.zeros((900, 1200), np.uint8)
        cv2.ellipse(image, (600, 450), (120, 28), 23, 0, 360, 180, -1)
        original = cv2.morphologyEx
        shapes = []
        def observe(source, *args, **kwargs):
            shapes.append(source.shape)
            return original(source, *args, **kwargs)
        with patch("particle_counter.cv2.morphologyEx", side_effect=observe):
            normalized = _robust_gray(image)
        self.assertTrue(shapes)
        self.assertLessEqual(max(max(s) for s in shapes), 256)
        self.assertEqual(normalized.shape, image.shape)
        truth = image > 0
        self.assertGreater(np.count_nonzero((normalized > 127) & truth) / truth.sum(), .95)

    def test_large_grain_in_small_roi_keeps_solid_interior_at_multiple_scales(self):
        for factor in (1, 2, 4):
            image = np.zeros((100 * factor, 140 * factor, 3), np.uint8)
            cv2.ellipse(image, (70 * factor, 50 * factor), (30 * factor, 12 * factor),
                        0, 0, 360, (180,) * 3, -1)
            result = analyze(image, mode="robust", min_area=30 * factor**2)
            self.assertEqual(len(result["particles"]), 1, factor)
            self.assertEqual(result["review_count"], 0, factor)
            truth = image[:, :, 0] > 0
            self.assertGreater(np.count_nonzero((result["mask"] > 0) & truth) / truth.sum(), .95)

    def test_shallow_neck_and_six_lobe_groups_have_instance_coverage(self):
        for number, spacing in ((2, 36), (6, 43)):
            image = np.zeros((200, 400, 3), np.uint8)
            # Three separate references keep the oversized-group prior explicit.
            for x in (60, 180, 300):
                cv2.ellipse(image, (x, 35), (24, 8), 0, 0, 360, (200,) * 3, -1)
            centers = [(60 + spacing * i, 130) for i in range(number)]
            for center in centers:
                cv2.ellipse(image, center, (24, 8), 0, 0, 360, (200,) * 3, -1)
            result = analyze(image, mode="robust")
            self.assertEqual(len(result["particles"]), 3 + number)
            self.assertEqual(result["review_count"], 0)
            predictions = [p for p in result["particles"] if p["cy_px"] > 100]
            # A count alone could hide one merge plus one false split.
            for x, y in centers:
                self.assertEqual(sum(abs(p["cx_px"] - x) < 12 and abs(p["cy_px"] - y) < 5
                                     for p in predictions), 1)
            truth = image[:, :, 0] > 0
            self.assertGreater(np.count_nonzero((result["mask"] > 0) & truth) / truth.sum(), .90)

    def test_robust_version_is_explicit_without_changing_classic_schema(self):
        image = np.zeros((100, 140, 3), np.uint8)
        self.assertEqual(analyze(image, mode="robust")["robust_algorithm_version"],
                         "bounded-flatfield-connected-cores-v2")
        self.assertNotIn("robust_algorithm_version", analyze(image))


if __name__ == "__main__":
    unittest.main()
