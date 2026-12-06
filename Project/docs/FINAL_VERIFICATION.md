# Final software verification

## Automatic separation and size distribution — 2026-12-06

Follow-up: conservative splitting now works for clear touching pairs even when
no isolated reference grains are visible. Separation also retains more visible
grain area by trimming only actual instance boundaries. On the dense photo
below, at the same threshold, the result changed from 207 to 221 candidates
(106 separated automatically), with 22 unresolved groups. The mask had 221
connected components. The updated Python suite passed 76 tests and 13 subtests.
The dense result remains partial, not a manually verified count.

Photo analysis now attempts separation in both modes without user input. The
default screen shows count, average area, and size distribution; the individual
sizes table and download use the same counted instances. Unresolved group
counts refer to source groups rather than every leftover watershed fragment.

On a user-supplied dense photo, the browser showed 207 counted candidates,
including 92 separated candidates, and 27 groups still unresolved. The result
photo and chart were inspected visually. The downloaded mask had 207 connected
components; CSV rows, JSON measurements and histogram frequency totals agreed.
This checks result consistency, not the true number or areas of physical grains.
The Python suite passed (75 tests plus 13 subtests), and the focused results
browser check passed, including import, scale, download, and mobile layout.

Observed on 2026-12-03, Linux, Python 3.14. This verifies software behavior only,
not real-sample accuracy, physical calibration or complete academic submission.

## Completed checks

- 57 unit/API/release tests passed before the final import-persistence patch.
- JavaScript syntax, Python compilation and `git diff --check` passed.
- All six browser smoke workflows passed: submission, ordinary photo workflow,
  automatic mode selection, Robust, optional browser camera and mocked SDK.
- A separately created virtual environment installed `requirements-tested.txt`;
  `pip check` and the same 57-test suite passed. An earlier run during concurrent
  edits failed with a syntax error; the corrected code was rerun successfully.
- Browser checks exercised actual PNG/JPEG upload, invalid-image recovery,
  automatic detection, ROI/keyboard controls, user scale, ZIP download and
  download invalidation after edits. Normal mode did not start a camera.
- Independent code review found no security concerns but identified imported
  library entries lost on restart. The final patch persists display names in
  sidecars and reloads the imported images on startup; corrupt metadata falls
  back to the stored filename. Startup also allows a missing default photo folder.
- Desktop/mobile layout checks at 1440×900, 1920×1080 and 390×844 reported no
  horizontal overflow. Larger empirical accessibility/user studies are not claimed.

The final persistence change receives a targeted regression check, not another
full test round, following the user's request for less testing. Existing test
files remain available for future maintenance.

## Release contents and limits

### User-facing presentation

The default screen now prioritizes individually counted grains, overlapping
groups, a partial/automatic result status and a next action. The large review
total, algorithm controls, rejected background and pixel-accounting diagnostics
are hidden under Advanced. Normal Results and exported overlays show counted
outlines and unresolved groups without rejected red noise. Physical size remains
unavailable until a user scale is supplied.

A focused browser smoke exercised disclosure, partial state, calibration,
save/download, import and mobile width. The running dashboard was also checked
on the user's photo: 131 individually counted candidates, 17 overlapping groups,
only Results/Original tabs visible, processing controls/diagnostics hidden, no
JavaScript errors. This is presentation verification, not a new accuracy study.
The result-rendering/export check confirms clean preview and overlay PNG agree.

### Cluster visibility follow-up

The missing-center failure was reproduced on the local photograph named
`WhatsApp Image 2026-11-17 at 19.23.23 (1).jpeg`. Dense clusters had high foreground
support but failed global shape gates. These are now reported as unresolved
before texture rejection when isolated-grain width evidence supports that
interpretation. Robust splitting uses that width evidence; Standard does not
force a watershed. Both modes partition raw foreground into accepted, uncertain,
rejected and unexplained support. Unresolved groups stay out of count and histogram.

The integrated Auto selector (`heuristic-shape-stability-v3`) selected Standard
threshold 78 on this local photo: 128 accepted candidates, 18 unresolved groups,
and zero unexplained threshold foreground pixels. This is not manual ground truth;
explicit rejection can still be wrong, and a group is not a grain-count estimate.
The running browser was checked on that photo and the Review view visually
showed the previously hidden center in yellow. Raw binary and Review previews
retain the original-image ROI alignment. The overall review total also includes
rejected specks/background, not just unresolved groups.

Verification was focused: 20 segmentation/cluster checks and the diagnostic-view
browser check were run during implementation; the integrated 9-test Auto module
passed. No full suite was rerun for this follow-up.

`python build_submission.py` builds `outputs/releases/grain-submission.zip` with
source, tests, documentation, an integrity manifest and a generated twelve-ellipse
fixture. Private photographs, SDK binaries, virtual environments and existing
outputs are excluded. The builder's archive/integrity and demo-count tests passed.
The synthetic fixture is not evidence of real-grain performance.

Areas remain px² by default. Optional mm² values use an explicitly unverified
user scale; metadata retains `calibrated: false`. Review totals must not be added
to the accepted candidate count. Dense overlap, uneven backgrounds and texture
can still require parameter adjustment or a better photograph.

Runtime dependencies include timezone data to satisfy the tested environment's
python-dateutil dependency. Versions in `requirements-tested.txt` record the
actual tested versions; Windows/macOS installation is not verified.

No commit, push, email, external upload or academic submission was performed.
See `SUBMISSION.md` for the outstanding report, experiment and video checklist.
