# Rice segmentation validation

## Reproduced issue

Local source: `foto/WhatsApp Image 2026-11-18 at 00.36.50.jpeg` (relative to repository root).
Image dimensions: 1446 × 1600. Classic mode with threshold 30, blur 5, minimum area
93 px² reproduces the screenshot: 88 accepted objects and 10 shape-filter exclusions.
These are algorithm outputs, not a manual reference count.

Refinement `bounded-flatfield-connected-cores-v2`: the same source at blur 5 and
minimum area 93 yields automatic threshold 113, 58 accepted candidates and 38
review regions. Auto plus analysis took 0.191 seconds in one parent verification.
This is a speed/stability refinement, not verified real-photo counting accuracy.
Masks remain at the original dimensions; only smooth background/gain estimation
is reduced to a bounded grid. Side-by-side and occluded groups remain unresolved.

A threshold sweep on the same image demonstrates why a larger count does not prove
better detection:

| Threshold | Accepted objects | Shape-filter exclusions |
| --- | --- | --- |
| 15 | 65 | 2 |
| 20 | 73 | 1 |
| 25 | 77 | 4 |
| 30 | 88 | 10 |
| 35 | 101 | 24 |
| 40 | 137 | 39 |

## Validation procedure

Implemented robust comparison on the same source, blur 5 and minimum area 93:
threshold 127 yielded 60 accepted candidates and 49 review regions; automatic
threshold 116 yielded 59 accepted candidates and 43 review regions. Review regions
include exclusions and unresolved groups, not a count of additional grains.
The normalized mask retains more dim grain bodies, while crowded groups are
explicitly withheld. No manually verified reference count exists for this image,
so these outputs do not establish improved counting accuracy.

1. Retain the original photograph and record mode, threshold, minimum area, blur,
   ROI and native dimensions for every comparison.
2. Compare Original, numbered Mask and Detections. Inspect missing dim grains,
   fragments within a single grain, merged touching grains and background detections.
3. Establish a manually reviewed reference on a manageable ROI. Label ambiguous
   overlap separately; do not invent a hidden-grain count.
4. Record false positives, false negatives, splits and merges, not only total count
   error: an extra split can cancel a missing grain in the aggregate count.
5. Compare classic and robust modes with identical source and ROI. Thresholds in a
   normalized intensity domain are not directly comparable to raw intensities.
6. Validate isolated long rotated grains separately from touching pairs. A distance
   transform can otherwise generate multiple seeds inside one elongated grain.
7. Keep uncertain/rejected-region counts separate from accepted candidates and from
   any manually established grain count. Review regions are not extra grains.
8. Repeat under small illumination/position changes and at the full-resolution SDK
   capture size. Passing synthetic tests does not establish accuracy on real samples.
9. Recalibrate physical units after resolution, magnification or optical setup changes.
   Until then, area remains projected contour area in px², not mm².

## Physical capture guidance

Use a stationary camera, focused sample plane, matte contrasting background and
soft diffuse illumination. Spread rice in a single layer without overlap where
possible. Lock exposure only after achieving a useful, unclipped brightness range.
No software configuration can physically improve lighting or reveal fully occluded
surfaces from a single image.
