"""Bounded, deterministic starting settings; scores are not rice probabilities.

Only settings are recommended: the segmentation algorithm and user's area
cutoff are never altered. Ambiguous/noise-only scenes still require review.
"""
import cv2
import numpy as np
from particle_counter import analyze, starting_threshold, _shape


_MAX_SIDE = 768


def _measure(result):
    binary = result['binary']
    x, y, w, h = result['roi']
    mask = result['mask'][y:y+h, x:x+w]
    outlines, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    accepted, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    areas = [cv2.contourArea(c) for c in accepted]
    # Area-weighted shape evidence prevents a hundred specks outvoting a body.
    plausible = sum(a for c, a in zip(accepted, areas)
                    if a >= 12 and _shape(c)[0] >= .85
                    and _shape(c)[1] >= .15 and 1.3 <= _shape(c)[2] <= 8)
    total = sum(areas)
    foreground = cv2.countNonZero(binary)
    diagnostics = result.get('foreground_diagnostics', {})
    unresolved_fraction = min(1., diagnostics.get('uncertain_foreground_px', 0) / max(1, foreground))
    unexplained_fraction = min(1., diagnostics.get('unexplained_foreground_px', 0) / max(1, foreground))
    uncertain = sum(r['reason'].startswith('uncertain') for r in result.get('review_regions', []))
    rejected = max(0, len(outlines) - len(accepted) - uncertain)
    coverage = cv2.countNonZero(cv2.bitwise_and(mask, binary)) / max(1, foreground)
    fraction = foreground / binary.size
    quality = plausible / max(1, total)
    score = (3 * quality + 2 * coverage + min(1., plausible / 100)
             - .65 * np.log1p(rejected) - .35 * np.log1p(len(accepted))
             - (2 * unresolved_fraction if diagnostics else 2 * uncertain / max(1, len(accepted) + uncertain))
             - 4 * unexplained_fraction
             - 8 * max(0., fraction - .45)) if plausible else -3. - fraction
    return dict(score=float(score), accepted=len(result['particles']), uncertain=uncertain,
                rejected=rejected, foreground_fraction=float(fraction),
                coverage=float(coverage), shape_quality=float(quality),
                plausible_area=float(plausible), unresolved_fraction=float(unresolved_fraction),
                unexplained_fraction=float(unexplained_fraction))


def recommend_detection(image, min_area=30, blur=5, roi=None, invert=False, separate_touching=True):
    """Return classic/robust settings plus auditable heuristic diagnostics.

    At most 14 candidate analyses on a <=768px ROI, then one full-resolution
    validation. Thresholds retain each mode's native intensity/contrast space.
    """
    if image is None or image.dtype != np.uint8 or image.ndim != 3 or image.shape[2] != 3:
        raise ValueError('Expected a uint8 BGR image')
    if min_area < 0 or not np.isfinite(min_area):
        raise ValueError('Minimum area must be finite and nonnegative')
    if blur not in (0, 3, 5, 7):
        raise ValueError('Blur must be 0, 3, 5, or 7')
    if type(separate_touching) is not bool:
        raise ValueError('Automatic separation must be boolean')
    height, width = image.shape[:2]
    x, y, w, h = roi if roi is not None else (0, 0, width, height)
    if x < 0 or y < 0 or w <= 0 or h <= 0 or x+w > width or y+h > height:
        raise ValueError('ROI must lie inside the image')
    crop = image[y:y+h, x:x+w]
    # Blur in original pixels BEFORE resizing; never silently enlarge smoothing.
    smooth = cv2.GaussianBlur(crop, (blur, blur), 0) if blur else crop
    ratio = min(1., _MAX_SIDE / max(w, h))
    small = cv2.resize(smooth, (max(1, round(w*ratio)), max(1, round(h*ratio))),
                       interpolation=cv2.INTER_AREA)
    area_scale = small.shape[0] * small.shape[1] / (w*h)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    oriented = 255-gray if invert else gray
    candidates, masks = [], []
    for mode in ('classic', 'robust'):
        otsu = starting_threshold(small, mode=mode, invert=invert)
        if mode == 'classic':
            base = 255-otsu if invert else otsu
            levels = [base-20, base, base+20, base+40,
                      *np.percentile(oriented, [98, 99, 99.7, 99.9])]
            thresholds = sorted({int(np.clip(round(v), 0, 254)) for v in levels})
            if invert:
                thresholds = sorted({255-v for v in thresholds})
        else:
            thresholds = sorted({int(np.clip(v, 0, 254))
                                 for v in (otsu-25, otsu, otsu+25, 160, 200, 235)})
        for threshold in thresholds:
            result = analyze(small, mode=mode, threshold=threshold,
                             min_area=min_area*area_scale, blur=0, invert=invert,
                             separate_touching=separate_touching)
            candidates.append(dict(mode=mode, threshold=threshold, **_measure(result)))
            masks.append(result['mask'] > 0)
    # Neighbor-mask overlap rewards stable bodies rather than maximum counts.
    for index, candidate in enumerate(candidates):
        others = [j for j, c in enumerate(candidates) if c['mode'] == candidate['mode'] and j != index]
        nearest = sorted(others, key=lambda j: abs(candidates[j]['threshold']-candidate['threshold']))[:2]
        stability = max((np.count_nonzero(masks[index] & masks[j]) /
                         max(1, np.count_nonzero(masks[index] | masks[j])) for j in nearest), default=0.)
        candidate['stability'] = float(stability)
        candidate['score'] += .8 * stability
    # Compare supported BODY AREA, not object totals: a high quantile that
    # retains only one of several dim bodies should not win by hiding the rest.
    supported_area = max(1., max(c['plausible_area'] for c in candidates))
    for candidate in candidates:
        candidate['supported_coverage'] = candidate['plausible_area'] / supported_area
        # A linear bonus lets a few clean highlights beat whole grain bodies:
        # omitting 99% of supported area must be a substantial penalty, not
        # merely the absence of a bonus. This compares body area, not counts.
        candidate['score'] = float(candidate['score'] + 3 + 3 * np.log(max(.01, candidate['supported_coverage'])))
    best = max(candidates, key=lambda c: c['score'])
    final = analyze(image, min_area=min_area, blur=blur, roi=roi, invert=invert,
                    mode=best['mode'], threshold=best['threshold'], separate_touching=separate_touching)
    full = _measure(final)
    confidence = 'low' if (best['shape_quality'] < .65 or best['score'] < 2 or full['accepted'] == 0
                           or full['unresolved_fraction'] > .35 or full['unexplained_fraction'] > .1) else 'moderate'
    reason = ('Plausible, stable foreground with limited rejected texture; manual verification required.'
              if confidence != 'low' else 'Low evidence: blank, noise, or ambiguous foreground; review required.')
    return dict(mode=best['mode'], threshold=best['threshold'], min_area=min_area, blur=blur,
                separate_touching=separate_touching,
                auto_selection=dict(method='heuristic-shape-stability-v4', score=float(best['score']),
                                    reason=reason, confidence=confidence, candidates=candidates,
                                    evaluation_size=[small.shape[1], small.shape[0]],
                                    area_scale=float(area_scale), full_resolution=full))
