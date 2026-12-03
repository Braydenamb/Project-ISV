"""Recommendation regressions use synthetic truth, not corpus count claims."""
import unittest
import cv2
import numpy as np
from particle_counter import analyze


class RecommendationTests(unittest.TestCase):
    def test_unexplained_grain_foreground_is_worse_than_visible_unresolved_group(self):
        from copy import deepcopy
        from auto_detection import _measure
        image = np.zeros((180, 500, 3), np.uint8)
        for x in (60, 135, 210, 285, 360, 435):
            cv2.ellipse(image, (x, 90), (24, 8), 20, 0, 360, (200,) * 3, -1)
        hidden = analyze(image, threshold=127, min_area=30)
        hidden['mask'][:, 250:] = 0
        hidden['particles'] = [p for p in hidden['particles'] if p['cx_px'] < 250]
        missing = int(np.count_nonzero(hidden['binary'][:, 250:]))
        hidden['foreground_diagnostics'] = {'unexplained_foreground_px': missing,
                                            'uncertain_foreground_px': 0}
        reviewed = deepcopy(hidden)
        reviewed['review_regions'] = [{'reason': 'uncertain_touching_group: withheld'}]
        reviewed['foreground_diagnostics'] = {'unexplained_foreground_px': 0,
                                              'uncertain_foreground_px': missing}
        self.assertGreater(_measure(reviewed)['score'], _measure(hidden)['score'])

    def test_real_pile_does_not_discard_nearly_all_supported_body_area(self):
        from pathlib import Path
        from auto_detection import recommend_detection
        path = Path(__file__).resolve().parents[2] / 'foto/WhatsApp Image 2026-11-17 at 19.23.23.jpeg'
        if not path.exists():
            self.skipTest('Local photo corpus not present')
        choice = recommend_detection(cv2.imread(str(path)), min_area=374, blur=5)
        selected = next(c for c in choice['auto_selection']['candidates']
                        if c['mode'] == choice['mode'] and c['threshold'] == choice['threshold'])
        # Retention guard, not a claim about the true number of grains.
        self.assertGreaterEqual(selected['supported_coverage'], .5)

    def test_textured_single_grain_prefers_classic_without_speck_explosion(self):
        from auto_detection import recommend_detection
        rng = np.random.default_rng(4)
        gray = np.clip(rng.normal(35, 25, (360, 480)), 0, 120).astype(np.uint8)
        cv2.ellipse(gray, (240, 200), (30, 9), 25, 0, 360, 190, -1)
        image = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        choice = recommend_detection(image, min_area=30, blur=5)
        self.assertEqual(choice['mode'], 'classic')
        result = analyze(image, **{k: choice[k] for k in ('mode', 'threshold', 'min_area', 'blur')})
        self.assertEqual(len(result['particles']), 1)
        self.assertEqual(choice['min_area'], 30)
        self.assertEqual(choice['blur'], 5)
        self.assertEqual(choice, recommend_detection(image, min_area=30, blur=5))
        self.assertTrue(choice['auto_selection']['method'].startswith('heuristic'))
        self.assertTrue(np.isfinite(choice['auto_selection']['score']))
        self.assertLessEqual(len(choice['auto_selection']['candidates']), 18)

    def test_uneven_lowcontrast_scene_prefers_robust(self):
        from auto_detection import recommend_detection
        gray = np.tile(np.linspace(20, 130, 480), (320, 1))
        truth = np.zeros(gray.shape, np.uint8)
        for x, y in [(70, 80), (230, 80), (400, 80), (90, 230), (320, 230)]:
            cv2.ellipse(truth, (x, y), (30, 9), 20, 0, 360, 1, -1)
        image = cv2.cvtColor((gray + truth*25).astype(np.uint8), cv2.COLOR_GRAY2BGR)
        choice = recommend_detection(image)
        self.assertEqual(choice['mode'], 'robust')
        self.assertEqual(choice['auto_selection']['full_resolution']['accepted'], 5)

    def test_blank_and_noise_are_low_confidence(self):
        from auto_detection import recommend_detection
        rng = np.random.default_rng(5)
        for gray in [np.zeros((200, 240), np.uint8), np.full((200, 240), 90, np.uint8),
                     rng.integers(0, 100, (200, 240), dtype=np.uint8)]:
            choice = recommend_detection(cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR))
            self.assertEqual(choice['auto_selection']['confidence'], 'low')
        self.assertEqual(recommend_detection(np.zeros((200, 240, 3), np.uint8))['auto_selection']['full_resolution']['accepted'], 0)

    def test_inverted_roi_preserves_user_settings(self):
        from auto_detection import recommend_detection
        image = np.full((900, 1100, 3), 230, np.uint8)
        cv2.ellipse(image, (600, 500), (100, 25), 35, 0, 360, (20,)*3, -1)
        cv2.ellipse(image, (50, 50), (40, 12), 0, 0, 360, (0,)*3, -1)
        choice = recommend_detection(image, min_area=125.5, blur=3, roi=(200, 200, 850, 650), invert=True)
        self.assertEqual(choice['min_area'], 125.5)
        self.assertEqual(choice['blur'], 3)
        self.assertEqual(choice['auto_selection']['full_resolution']['accepted'], 1)
        self.assertLessEqual(max(choice['auto_selection']['evaluation_size']), 768)
        self.assertTrue(0 <= choice['threshold'] <= 255)

    def test_high_user_area_cutoff_is_not_silently_retuned(self):
        from auto_detection import recommend_detection
        image = np.zeros((240, 320, 3), np.uint8)
        cv2.ellipse(image, (160, 120), (30, 9), 15, 0, 360, (200,)*3, -1)
        choice = recommend_detection(image, min_area=100000)
        self.assertEqual(choice['min_area'], 100000)
        self.assertEqual(choice['auto_selection']['full_resolution']['accepted'], 0)
        self.assertEqual(choice['auto_selection']['confidence'], 'low')

    def test_invalid_inputs_are_rejected(self):
        from auto_detection import recommend_detection
        image = np.zeros((100, 120, 3), np.uint8)
        for kwargs in [dict(min_area=-1), dict(min_area=float('nan')), dict(blur=9),
                       dict(roi=(0, 0, 121, 100)), dict(roi=(-1, 0, 10, 10))]:
            with self.assertRaises(ValueError):
                recommend_detection(image, **kwargs)
        with self.assertRaises(ValueError):
            recommend_detection(image[:, :, 0])

    def test_real_noise_photo_regression_when_fixture_available(self):
        from pathlib import Path
        from auto_detection import recommend_detection
        path = Path(__file__).resolve().parents[2] / 'foto/WhatsApp Image 2026-11-17 at 19.27.38.jpeg'
        if not path.exists():
            self.skipTest('Local photo corpus not present')
        choice = recommend_detection(cv2.imread(str(path)), min_area=374)
        self.assertEqual(choice['mode'], 'classic')
        self.assertEqual(choice['auto_selection']['full_resolution']['accepted'], 1)
        self.assertEqual(choice['auto_selection']['full_resolution']['uncertain'], 0)


if __name__ == '__main__':
    unittest.main()
