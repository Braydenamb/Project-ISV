import cv2
import numpy as np
import pytest
from particle_counter import analyze


def scene():
    image = np.zeros((300, 420, 3), np.uint8)
    centers = [(50, 45), (140, 45), (230, 45), (320, 45), (150, 170), (150, 202)]
    for cx, cy in centers:
        cv2.ellipse(image, (cx, cy), (34, 18), 0, 0, 360, (210, 210, 210), -1)
    return image, centers


@pytest.mark.parametrize('mode', ['classic', 'robust'])
def test_touching_pair_has_disjoint_bodies_and_one_centroid_each(mode):
    image, centers = scene()
    result = analyze(image, 100, 150, mode=mode, separate_touching=True)
    assert len(result['particles']) == len(centers)
    assert result['separated_count'] == 2
    for cx, cy in centers:
        matches = [p for p in result['particles'] if np.hypot(p['cx_px']-cx, p['cy_px']-cy) < 12]
        assert len(matches) == 1
    assert cv2.connectedComponents(result['mask'])[0]-1 == len(centers)
    assert not np.any((result['mask'] > 0) & (result['binary'] == 0))
    assert result['foreground_diagnostics']['unexplained_foreground_px'] == 0


def test_long_isolated_body_roi_coordinates_and_legacy_unchanged():
    image, _ = scene()
    cv2.ellipse(image, (310, 220), (65, 12), -15, 0, 360, (210, 210, 210), -1)
    before = image.copy()
    legacy = analyze(image, 100, 150)
    explicit = analyze(image, 100, 150, separate_touching=False)
    assert np.array_equal(legacy['mask'], explicit['mask'])
    result = analyze(image, 100, 150, roi=(10, 10, 395, 280), separate_touching=True)
    assert len([p for p in result['particles'] if np.hypot(p['cx_px']-310, p['cy_px']-220) < 15]) == 1
    assert result['mask'].shape == image.shape[:2]
    assert result['binary'].shape == (280, 395)
    assert np.array_equal(before, image)


def test_many_touching_grains_are_measured_individually_not_one_group():
    image, centers = scene()
    for cy in (234, 266):
        cv2.ellipse(image, (150, cy), (34, 18), 0, 0, 360, (210, 210, 210), -1)
        centers.append((150, cy))
    result = analyze(image, 100, 150, separate_touching=True)
    assert len(result['particles']) == len(centers)
    assert result['separated_count'] == 4
    assert cv2.connectedComponents(result['mask'])[0]-1 == len(centers)
    assert all(p['area_px2'] < 2300 for p in result['particles'])
