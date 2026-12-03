"""Conservative cluster accounting, not ground-truth rice accuracy."""
import cv2
import numpy as np
import pytest
from particle_counter import analyze, _split_touching


def test_split_lobes_must_match_isolated_body_width():
    image = np.zeros((100, 160), np.uint8)
    for x in (45, 88):
        cv2.ellipse(image, (x, 50), (24, 8), 0, 0, 360, 255, -1)
    contours, _ = cv2.findContours(image, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    assert len(_split_touching(contours[0], 30, 600, body_width=16)) == 2
    assert _split_touching(contours[0], 30, 600, body_width=4) == []


@pytest.mark.parametrize('mode', ['classic', 'robust'])
def test_low_compactness_thick_cluster_is_not_floor_texture(mode):
    image = np.zeros((200, 1100, 3), np.uint8)
    for x in (60, 180, 300):
        cv2.ellipse(image, (x, 35), (24, 8), 0, 0, 360, (220,)*3, -1)
    for i in range(22):
        cv2.ellipse(image, (60+43*i, 130), (24, 8), 0, 0, 360, (220,)*3, -1)
    result = analyze(image, mode=mode)
    assert len(result['particles']) == 3
    assert result['uncertain_count'] == 1
    assert result['background_excluded'] == 0


def test_export_keeps_diagnostics_not_image_array(tmp_path):
    import json
    from particle_counter import save_result
    result = analyze(scene())
    save_result(result, 'synthetic.png', tmp_path)
    summary = json.loads((tmp_path/'summary.json').read_text())
    assert summary['foreground_diagnostics'] == result['foreground_diagnostics']
    assert 'review_overlay' not in summary


def scene():
    image = np.zeros((360, 520, 3), np.uint8)
    for x in (60, 180, 300, 420):
        cv2.ellipse(image, (x, 40), (28, 9), 0, 0, 360, (220,)*3, -1)
    # Dense many-lobed group with a very low global compactness.
    for row in range(6):
        for col in range(5):
            cv2.ellipse(image, (100+44*col, 110+16*row), (28, 9),
                        0, 0, 360, (220,)*3, -1)
    return image


@pytest.mark.parametrize('mode', ['classic', 'robust'])
def test_large_group_is_uncertain_not_missing_or_one_huge_particle(mode):
    image = scene()
    result = analyze(image, mode=mode)
    groups = [r for r in result.get('review_regions', []) if r['reason'].startswith('uncertain')]
    assert groups
    assert len(result['particles']) == 4
    assert result['mask'][150, 180] == 0
    assert result['review_overlay'].shape == image.shape
    assert np.any(np.all(result['review_overlay'] == (0, 255, 255), axis=2))
    assert not np.any(np.all(result['review_overlay'] == (0, 255, 0), axis=2))
    d = result['foreground_diagnostics']
    assert d['plausible_unresolved_foreground_px'] > 10000
    assert d['raw_foreground_px'] == sum(d[k] for k in (
        'accepted_foreground_px', 'uncertain_foreground_px',
        'rejected_foreground_px', 'unexplained_foreground_px'))


@pytest.mark.parametrize('mode', ['classic', 'robust'])
def test_all_exclusion_reasons_are_visible_and_texture_stays_rejected(mode):
    image = scene()
    image[80:] = 0
    cv2.circle(image, (450, 160), 2, (220,)*3, -1)
    cv2.ellipse(image, (0, 250), (28, 9), 0, 0, 360, (220,)*3, -1)
    cv2.line(image, (90, 120), (90, 280), (220,)*3, 2)
    for y in range(130, 280, 18):
        cv2.line(image, (90, y), (170, y), (220,)*3, 2)
    result = analyze(image, mode=mode)
    reasons = [r['reason'].split(':')[0] for r in result.get('review_regions', [])]
    assert set(reasons) == {'rejected_min_area', 'rejected_border', 'rejected_background'}
    assert result['border_excluded'] == result['background_excluded'] == 1
    assert result['uncertain_count'] == 0
    assert result['rejected_count'] == result['review_count'] == 3
