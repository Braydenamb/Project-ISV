# Final software verification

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
