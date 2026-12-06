"""Bounded, image-supported instance watershed; unsupported lobes stay review-only."""
import cv2
import numpy as np

VERSION = 'image-distance-cores-partial-v2'


def prepare_instances(contours, binary, gray, min_area, shape, split_touching):
    h, w = binary.shape
    refs = []
    for c in contours:
        a = cv2.contourArea(c)
        s, compact, aspect = shape(c)
        bx, by, bw, bh = cv2.boundingRect(c)
        if a >= min_area and s >= .94 and compact >= .12 and 1.5 <= aspect <= 6 and bx > 0 and by > 0 and bx+bw < w and by+bh < h:
            refs.append((a, min(cv2.minAreaRect(c)[1])))
    reference = float(np.median([a for a, _ in refs])) if len(refs) >= 3 else None
    width = float(np.median([b for _, b in refs])) if reference else None
    prepared, reviews = [], []
    boundary_mask = np.zeros_like(binary)
    separated, groups, limited = 0, 0, 0
    remaining_groups = 0
    for c in contours:
        a = cv2.contourArea(c)
        bx, by, bw, bh = cv2.boundingRect(c)
        s, compact, aspect = shape(c)
        if a < min_area or bx == 0 or by == 0 or bx+bw == w or by+bh == h:
            prepared.append(c)
            continue
        suspected = (a > 1.55*reference or s < .9) if reference else .65 <= s < .97 and compact >= .12
        if not suspected:
            prepared.append(c)
            continue
        if width is None or reference is None:
            # A photo containing only a pair has no isolated reference. Use
            # the existing strict multi-lobe splitter only on solid silhouettes.
            if max(bw, bh) <= 512 and bw * bh <= 150_000:
                source = binary[by:by+bh, bx:bx+bw]
                local = np.array([[[bx, by]]], dtype=np.int32)
                silhouette = np.zeros_like(source)
                cv2.drawContours(silhouette, [c-local], -1, 255, -1)
                if not np.any((silhouette > 0) & (source == 0)):
                    pieces = split_touching(c, min_area, None)
                    if pieces:
                        combined = np.zeros_like(source)
                        cv2.drawContours(combined, [piece-local for piece in pieces], -1, 255, -1)
                        if cv2.connectedComponents(combined)[0] == len(pieces) + 1:
                            boundary_mask[by:by+bh, bx:bx+bw] |= (silhouette > combined).astype(np.uint8)
                            prepared.extend(pieces)
                            separated += len(pieces)
                            groups += 1
                            continue
            prepared.append(c)
            continue
        groups += 1
        origin = np.array([[[bx-2, by-2]]], dtype=np.int32)
        support = np.zeros((bh+4, bw+4), np.uint8)
        cv2.drawContours(support, [c-origin], -1, 255, -1)
        support[2:bh+2, 2:bw+2] &= binary[by:by+bh, bx:bx+bw]
        # No downsampled masks or fabricated hidden pixels. Very large groups
        # are explicitly retained rather than allocating unbounded watershed work.
        if max(support.shape) > 2048 or support.size > 2097152:
            limited += 1
            remaining_groups += 1
            reviews.append((c, 'uncertain_touching_group: computation bound'))
            continue
        distance = cv2.distanceTransform(support, cv2.DIST_L2, 5)
        if np.count_nonzero(distance >= .25*width) < .12*reference:
            reviews.append((c, 'rejected_background: no grain-width interior'))
            continue
        intensity = np.zeros_like(support)
        intensity[2:bh+2, 2:bw+2] = gray[by:by+bh, bx:bx+bw]
        smooth = cv2.GaussianBlur(intensity, (0, 0), max(.7, .07*width))
        candidates = []
        for level in (.23, .30, .38, .45, .48, .51, .55, .60):
            candidates.append((distance > level*width).astype(np.uint8))
        values = smooth[distance > .2*width]
        if len(values):
            for quantile in (30, 45, 60):
                candidate = ((smooth > np.percentile(values, quantile)) & (distance > .18*width)).astype(np.uint8)
                radius = max(1, round(width*.07))
                candidate = cv2.morphologyEx(candidate, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2*radius+1, 2*radius+1)))
                candidates.append(candidate)
        best, best_score = [], -1
        for candidate in candidates:
            n, labels, stats, _ = cv2.connectedComponentsWithStats(candidate)
            cores, score = [], 0.
            for label in range(1, n):
                if stats[label, cv2.CC_STAT_AREA] < max(4, .035*reference):
                    continue
                yy, xx = np.where(labels == label)
                points = np.column_stack((xx, yy)).astype(np.int32).reshape(-1, 1, 2)
                sides = sorted(cv2.minAreaRect(points)[1])
                if sides[0] <= 0 or not 1.25 <= sides[1]/sides[0] <= 9 or sides[1] > 4.8*width:
                    continue
                cores.append((labels == label))
                score += min(float(len(xx)), .4*reference)
            if 2 <= len(cores) <= 256 and score > best_score:
                best, best_score = cores, score
        if not best:
            remaining_groups += 1
            reviews.append((c, 'uncertain_touching_group: no distinct supported cores'))
            continue
        markers = np.zeros(support.shape, np.int32)
        markers[support == 0] = 1
        for i, core in enumerate(best, 2):
            markers[core] = i
        cv2.watershed(cv2.cvtColor(smooth, cv2.COLOR_GRAY2BGR), markers)
        # Keep the watershed line, and trim one side only where different
        # instances still touch diagonally. Do not erode the outer grain edges.
        grain_labels = np.where((markers >= 2) & (support > 0), markers, 0).astype(np.float32)
        nearby = cv2.dilate(grain_labels, np.ones((3, 3), np.uint8))
        watershed_gap = (markers == -1) | ((grain_labels > 0) & (nearby > grain_labels))
        local_boundary = ((watershed_gap > 0) & (support > 0)).astype(np.uint8)
        boundary_mask[by:by+bh, bx:bx+bw] |= local_boundary[2:bh+2, 2:bw+2]
        pieces = []
        unresolved = []
        for label in range(2, len(best)+2):
            part = ((markers == label) & (support > 0) & (watershed_gap == 0)).astype(np.uint8)
            outlines, _ = cv2.findContours(part, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            if len(outlines) != 1:
                unresolved.extend(outlines)
                continue
            p = outlines[0]
            area = cv2.contourArea(p)
            sol, comp, asp = shape(p)
            pw = min(cv2.minAreaRect(p)[1])
            if (max(min_area, .30*reference) <= area <= 1.9*reference and sol >= .80 and comp >= .12
                    and 1.3 <= asp <= 8 and .4*width <= pw <= 1.8*width):
                pieces.append(p+origin)
            else:
                unresolved.extend(outlines)
        # Background-owned support is unresolved, never silently counted.
        background_part = ((markers == 1) & (support > 0) & (watershed_gap == 0)).astype(np.uint8)
        background_outlines, _ = cv2.findContours(background_part, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        unresolved.extend(background_outlines)
        if not pieces or any(cv2.contourArea(p) >= min_area for p in unresolved):
            remaining_groups += 1
        if pieces:
            prepared.extend(pieces)
            separated += len(pieces)
        # Only unsupported basins are yellow, never the enclosing boundary mesh.
        for p in unresolved:
            reviews.append((p+origin, 'uncertain_touching_group: unsupported residual basin'))
    return prepared, reviews, {'separate_touching': True, 'separation_algorithm_version': VERSION,
        'separated_count': separated, 'separation_groups_examined': groups,
        'remaining_uncertain_groups': remaining_groups,
        'separation_limited_groups': limited, 'separation_reference_area_px2': reference,
        'separation_reference_width_px': width, '_boundary_mask': boundary_mask}
