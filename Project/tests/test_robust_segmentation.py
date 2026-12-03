"""Deterministic synthetic regressions; not physical rice accuracy claims."""
import unittest

import cv2
import numpy as np

from particle_counter import analyze, starting_threshold


def grains():
    image = np.zeros((240, 360, 3), np.uint8)
    for center, angle in [((60, 60), 0), ((170, 60), 43), ((280, 60), 88),
                          ((90, 170), 137), ((240, 170), 25)]:
        cv2.ellipse(image, center, (30, 8), angle, 0, 360, (220,)*3, -1)
    return image


class RobustTests(unittest.TestCase):
    def test_opt_in_mode_retains_isolated_rotated_long_grains(self):
        image = grains()
        classic = analyze(image)
        explicit = analyze(image, mode="classic")
        self.assertEqual(classic.keys(), explicit.keys())
        for key in classic:
            if isinstance(classic[key], np.ndarray):
                np.testing.assert_array_equal(classic[key], explicit[key])
            else:
                self.assertEqual(classic[key], explicit[key])
        result = analyze(image, mode="robust")
        self.assertEqual(len(result["particles"]), 5)
        self.assertEqual(result["mode"], "robust")
        self.assertEqual(result["review_regions"], [])
        self.assertEqual(result["review_count"], 0)
        self.assertEqual(set(np.unique(result["binary"])), {0, 255})
        with self.assertRaisesRegex(ValueError, "mode|Mode"):
            analyze(image, mode="magic")

    def test_constrained_watershed_splits_only_supported_touching_group(self):
        image = grains()
        # Two rice-shaped lobes joined by a neck, away from isolated references.
        cv2.ellipse(image, (155, 115), (24, 8), 0, 0, 360, (220,)*3, -1)
        cv2.ellipse(image, (198, 115), (24, 8), 0, 0, 360, (220,)*3, -1)
        self.assertEqual(len(analyze(image)["particles"]), 6)
        result = analyze(image, mode="robust")
        self.assertEqual(len(result["particles"]), 7)
        self.assertEqual(result["review_count"], 0)
        self.assertTrue(all(p["area_px2"] >= 30 for p in result["particles"]))
        repeated = analyze(image, mode="robust")
        self.assertEqual(result["particles"], repeated["particles"])
        np.testing.assert_array_equal(result["mask"], repeated["mask"])

    def test_unresolved_group_is_yellow_review_not_a_confirmed_particle(self):
        image = grains()
        cv2.ellipse(image, (170, 115), (28, 15), 0, 0, 360, (220,)*3, -1)
        result = analyze(image, roi=(20, 20, 320, 200), mode="robust")
        self.assertEqual(len(result["particles"]), 5)
        self.assertEqual(result["review_count"], 1)
        region = result["review_regions"][0]
        self.assertEqual(set(region), {"x", "y", "width", "height", "reason"})
        self.assertLessEqual(region["x"], 170)
        self.assertGreater(region["x"] + region["width"], 170)
        self.assertLessEqual(region["y"], 115)
        self.assertGreater(region["y"] + region["height"], 115)
        self.assertIn("uncertain", region["reason"])
        self.assertEqual(result["mask"][115, 170], 0)
        self.assertTrue(np.any(np.all(result["overlay"] == (0, 255, 255), axis=2)))
        self.assertFalse(np.any(result["mask"][:20]))
        self.assertEqual(result["binary"].shape, (200, 320))

    def test_texture_rejections_are_red_with_reasons_and_border_exclusion(self):
        image = np.zeros((240, 400, 3), np.uint8)
        cv2.ellipse(image, (45, 60), (20, 7), 30, 0, 360, (255,)*3, -1)
        cv2.line(image, (110, 30), (110, 190), (255,)*3, 3)
        for y in range(40, 190, 20):
            cv2.line(image, (110, y), (180, y), (255,)*3, 3)
        cv2.circle(image, (300, 100), 45, (255,)*3, 2)
        cv2.ellipse(image, (5, 220), (20, 7), 0, 0, 360, (255,)*3, -1)
        for invert in (False, True):
            result = analyze(255-image if invert else image, invert=invert, mode="robust")
            self.assertEqual(len(result["particles"]), 1)
            self.assertEqual(result["background_excluded"], 2)
            self.assertEqual(result["border_excluded"], 1)
            self.assertEqual(result["review_count"], 3)
            self.assertTrue(all(r["reason"].startswith("rejected") for r in result["review_regions"]))
            for region in result["review_regions"]:
                crop = result["overlay"][region["y"]:region["y"]+region["height"],
                                         region["x"]:region["x"]+region["width"]]
                self.assertTrue(np.any(np.all(crop == (0, 0, 255), axis=2)))
            self.assertEqual(result["mask"][100, 300], 0)
            self.assertEqual(result["mask"][100, 110], 0)

    def test_small_rejections_are_reported_and_exports_keep_contour_area(self):
        import json
        import tempfile
        from pathlib import Path
        from particle_counter import save_result
        image = grains()
        cv2.circle(image, (170, 115), 2, (220,)*3, -1)
        result = analyze(image, mode="robust")
        self.assertEqual(result["review_count"], 1)
        self.assertIn("rejected_min_area", result["review_regions"][0]["reason"])
        self.assertEqual(result["mask"][115, 170], 0)
        outlines, _ = cv2.findContours(result["mask"], cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        self.assertEqual(sorted(p["area_px2"] for p in result["particles"]),
                         sorted(cv2.contourArea(c) for c in outlines))
        with tempfile.TemporaryDirectory() as directory:
            save_result(result, "synthetic.png", directory)
            summary = json.loads((Path(directory) / "summary.json").read_text())
            self.assertEqual(summary["review_regions"], result["review_regions"])
            self.assertEqual(summary["mode"], "robust")
            for filename in ["binary.png", "mask.png", "overlay.png", "particles.csv", "dashboard.png"]:
                self.assertTrue((Path(directory) / filename).is_file())

    def test_dense_but_separated_dim_grains_keep_full_bodies(self):
        image = np.zeros((240, 360, 3), np.uint8)
        for y in range(30, 211, 20):
            for x in range(45, 316, 54):
                cv2.ellipse(image, (x, y), (24, 8), 0, 0, 360, (60,)*3, -1)
        result = analyze(image, mode="robust")
        self.assertEqual(len(result["particles"]), 60)
        truth = image[:, :, 0] > 0
        self.assertGreater(np.count_nonzero((result["mask"] > 0) & truth) / truth.sum(), 0.95)
        self.assertEqual(result["review_count"], 0)

    def test_auto_threshold_uses_robust_preprocessing_of_roi(self):
        from particle_counter import _robust_gray
        image = (grains().astype(np.float32) * 0.22 + 8).astype(np.uint8)
        roi = (15, 15, 320, 210)
        crop = cv2.cvtColor(image[15:225, 15:335], cv2.COLOR_BGR2GRAY)
        crop = cv2.GaussianBlur(crop, (5, 5), 0)
        expected, _ = cv2.threshold(_robust_gray(crop), 0, 255,
                                    cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        value = starting_threshold(image, blur=5, roi=roi, mode="robust")
        self.assertEqual(value, int(expected))
        self.assertNotEqual(value, starting_threshold(image, blur=5, roi=roi))
        self.assertEqual(len(analyze(image, threshold=value, blur=5, roi=roi,
                                     mode="robust")["particles"]), 5)
        with self.assertRaises(ValueError):
            starting_threshold(image, mode="typo")

    def test_uneven_dim_illumination_and_threshold_control(self):
        truth = grains()[:, :, 0] > 0
        illumination = np.linspace(0.23, 0.80, 360)[None, :]
        gray = np.clip((truth * 95 + 18) * illumination, 0, 255).astype(np.uint8)
        image = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        self.assertLess(len(analyze(image)["particles"]), 5)
        for invert in (False, True):
            source = 255-image if invert else image
            result = analyze(source, mode="robust", invert=invert)
            self.assertEqual(len(result["particles"]), 5)
            self.assertGreater(np.count_nonzero((result["mask"] > 0) & truth) / truth.sum(), 0.90)
            empty = analyze(source, threshold=255, mode="robust", invert=invert)
            self.assertFalse(np.any(empty["binary"]))
            self.assertEqual(empty["particles"], [])
        low = analyze(image, threshold=80, mode="robust")["binary"]
        high = analyze(image, threshold=210, mode="robust")["binary"]
        self.assertGreater(np.count_nonzero(low), np.count_nonzero(high))


if __name__ == "__main__":
    unittest.main()
