# Submission guide — software component

## What this package is

Grain implements **Particle Counter & Size Distribution Analyzer**, ISV Topic 10.
It is a local photo-analysis application using deterministic OpenCV image
processing, not a pretrained recognition model. The package is the software
component only. It is not the final report, physical calibration certificate or
complete academic submission. The official requirements remain in [RULES.md](RULES.md).

## A reproducible demo, from launch to export

1. Extract `grain-submission.zip`, open `Grain/Project`, create/activate a Python
   environment and install `requirements.txt` as described in the README.
2. Run `python web_app.py`. If needed, open `http://127.0.0.1:8765`.
3. Select **SYNTHETIC-demo-12-particles.png**. It contains exactly twelve generated,
   separated ellipses on a dark background. It is not a physical rice image.
4. Allow Auto to initialize. Then inspect Standard mode at threshold 127,
   minimum area 30 px² and smoothing 5 for the deterministic fixture check.
   The expected twelve contours test software behavior, not real-sample accuracy.
5. Compare Results and Original. Advanced exposes Accepted mask, Raw binary and
   Review for technical inspection. The raw threshold
   view is before filtering; the accepted mask is after filtering. Review shows
   unresolved groups in yellow and rejections in red. A missing mask region is
   not proof of empty background. Drag an ROI that encloses fewer
   objects; inspect excluded boundary regions. Reset ROI to the entire image.
6. Use `+` / `-` while not typing in a field to change the threshold. Inspect
   how the mask and histogram change. Restore the intended threshold.
7. Import an actual JPEG/PNG photograph. Use separated stationary grains and
   even illumination. Record the source, setup, resolution and analysis settings.
8. Compare Auto's suggested Standard/Robust mode with the actual mask. Inspect
   review reasons. Accepted candidates are not automatically verified grains.
9. Optionally enter a scale in mm/px and a reference description. This performs
   a mathematical conversion only. The application explicitly retains an
   **unverified user scale** status and does not certify calibration.
10. Save, download the export ZIP, and inspect `summary.json`, `particles.csv`,
    original image, numbered mask and histogram. Retain the bundle with the
    experiment record. Results are full resolution; browser previews may be smaller.

## Interpretation

- Standard thresholds raw grayscale; Robust thresholds normalized contrast.
  Their threshold numbers do not represent the same physical quantity.
- Auto compares a bounded deterministic candidate set, using shape, foreground
  support, noise and stability. Its confidence is not an accuracy percentage.
- Green means accepted candidate; yellow means unresolved; red means rejected.
  Do not add the review count to the accepted count.
- Both modes expose unresolved clusters. Standard withholds them without
  forced splitting; Robust attempts evidence-constrained separation. Groups
  without defensible boundaries stay out of the count and size histogram.
- Auto records unresolved/unexplained foreground fractions and penalizes
  unexplained loss. This does not turn ambiguous groups into ground truth.
- Contour area is projected area in **px²**. Interior holes are not subtracted.
  Boundary-touching and undersized objects are excluded. Review/export metadata
  explains rejected regions. Conservative splitting can affect contour area.
- A manually entered scale converts `A_mm² = A_px² × s²`, but scale validity
  depends on the physical reference, acquisition plane, magnification, resolution,
  perspective and uncertainty. User-scale values are not validated measurements.
- Texture can pass shape filters; touching/overlapping grains can merge or be
  withheld for review. An ROI can remove irrelevant textured background.
- No volume, mass, rice variety or quality classification is inferred.

## Evidence still required for the complete UAS

The following are deliberately not fabricated by the application:

- [ ] Group number, 4–5 member identities and actual division of work.
- [ ] Actual optical/sensor setup, sensor specifications, lighting and distances,
      with a clear system block diagram.
- [ ] A traceable in-plane size reference and scale measurement under unchanged
      acquisition settings; repeatability, residual error and uncertainty analysis.
- [ ] Manual count/reference annotations and measured count/area error on real
      samples, including difficult overlapping/background cases.
- [ ] Tests with small physical position and illumination changes.
- [ ] Final PDF with introduction/theory/design/results, the required four chapters,
      PDF bookmarks, and no more than eight core pages for Chapters 1–4.
- [ ] Actual setup-to-results video linked inside that report.
- [ ] Source citations and license review before redistributing third-party images.
- [ ] Submission at the actual UAS time using the official recipient and subject.

The supplied demo is generated by this project, not derived from a dataset.
Private photos, the external camera SDK and external datasets are excluded from
the portable software ZIP. No email, upload, commit or external submission is
performed by the package builder.

## Engineering checks

```bash
python -m unittest discover -s tests -v
node --check web/app.js
python -m tests.submission_browser_smoke
python -m tests.auto_detection_browser_smoke
python -m tests.robust_browser_smoke
python build_submission.py
```

Node is only needed for the optional JavaScript syntax check. Browser checks need
Playwright and Chromium; normal operation needs neither. Tests establish bounded
software behavior, not optical accuracy or deployment security certification.
The server is loopback-only, has no user accounts and must not be publicly exposed.

See [FINAL_VERIFICATION.md](FINAL_VERIFICATION.md) for observed execution results.
