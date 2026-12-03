# Grain — Particle Counter & Size Distribution Analyzer

**ISV Topic 10 · Photo-analysis application · Classical OpenCV, no pretrained AI.**

Import a JPEG/PNG photograph, let Auto compare Standard and Robust detection,
inspect the numbered mask and review regions, adjust the ROI/threshold, and
download a reproducible result bundle. The dashboard runs locally and does not
request camera permissions in its normal workflow. No CDN or online service is
needed after installing the Python dependencies.

The default interface is result-first: **individually counted grains, whether
overlap makes the result partial, and what to do next**. Normal users do not need
to choose an algorithm or understand thresholds. Processing controls, rejected
background totals and diagnostic images are available under Advanced rather
than competing with the result. The main photo and exported overlay highlight
counted grains and overlapping groups without painting rejected noise red.

For ordinary use: import a photo, read the result, spread overlapping grains and
retake when the count is partial, then save/download the result. Physical size
requires a supplied scale; missing calibration is shown as unavailable, not mm².

This is the **software deliverable**, not a claim that the entire UAS is complete.
Real-sample ground truth, validated physical calibration, the final PDF, group
details and the demo video require separate evidence. See
[submission checklist](docs/SUBMISSION.md) and [verification](docs/FINAL_VERIFICATION.md).

## Run

```bash
cd Project
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python web_app.py
```

On Windows, activate with `.venv\Scripts\activate` instead of `source`.
Tested on Linux/Python 3.14; other operating systems are not verified. Runtime
dependencies are NumPy, OpenCV and Matplotlib; Playwright is optional for tests.
`requirements-tested.txt` records actual development versions, not a guarantee
that wheels are available for every platform.

Open **http://127.0.0.1:8765**. Stop with Ctrl+C. The server binds only to loopback;
do not expose it publicly. Arguments: `--no-browser`, `--port 8766`,
`--photos /path/to/photos`, `--output /path/to/results`.
Default photographs are in `../foto`; default results are in
`outputs/web_dashboard`. Packaged releases include a clearly named 12-ellipse
**synthetic** demo; it is not a physical experiment or accuracy benchmark.

## Inspect a photo

1. **Import photos** adds JPEG/PNG copies without modifying the originals.
   Select an existing photo in the library if available.
2. **Auto choose mode & threshold** initializes each new photo. The displayed
   recommendation is heuristic, not a measured accuracy percentage.
3. Compare **Results** and **Original**. Open Advanced for **Accepted mask**,
   **Raw binary** and **Review** when investigating an unexpected result.
   Raw binary shows threshold foreground before object filtering; Accepted mask shows
   only accepted candidates. Review isolates yellow unresolved groups and red
   rejected regions. A dark hole in the accepted mask is not necessarily empty
   background: inspect Raw binary and Review to see what was withheld.
   Green outlines identify accepted candidates, not manually verified grains.
4. Drag a rectangular ROI on the image. Adjust threshold, polarity, minimum
   contour area or smoothing when needed. Reset ROI returns to the full image.
5. Expand measurements/review details and inspect the histogram. Review totals
   must not be added to the accepted count. Unresolved groups are withheld from
   both candidate count and size distribution; one group may contain several
   grains. Standard reports these groups without forced separation. Robust
   attempts conservative separation using isolated-grain evidence and retains
   groups for review when a defensible split is unavailable.
6. Optionally supply a pixel-to-mm scale and reference description. This only
   performs `area_mm² = area_px² × scale²`; it does **not** validate calibration.
   Keep the acquisition plane, magnification and resolution fixed. Default areas
   and histogram stay in px². Never present user-scale values as calibrated data
   without independent reference measurements and uncertainty analysis.
7. **Save results**, then **Download export** for the ZIP. It includes the source
   image, masks, overlay, CSV/JSON measurements, histogram and dashboard snapshot.
   Changing analysis settings invalidates the previous download link.

- Drag on the image to select an ROI; Reset ROI restores the full image.
- Use `+` / `-` for threshold, left/right arrows for photos, and `S` to save.
- Settings trigger detection immediately, without an artificial adjustment pause.
  If analysis is already running, the latest settings are processed as soon as it
  finishes, rather than queuing every key press. Previous results stay visible;
  Save is disabled until analysis with the current settings completes.
- Advanced settings and measurements are expandable.
- Settings last only until page reload. Save before refreshing.
- Import supports PNG/JPEG with bounded payload and dimensions. Unsupported,
  corrupt and oversized input produces an explicit error. No TIFF/HEIC support.
- Exports preserve the original full-resolution image and measurement settings.
  Every ZIP is a separate snapshot; ordinary per-photo result folders can be replaced.

## Build the portable software package

```bash
python build_submission.py
```

Creates `outputs/releases/grain-submission.zip`: source, tests, instructions,
SHA-256 manifest and synthetic demo. Private photos, datasets, camera runtime,
virtualenv and previous outputs are deliberately excluded. Extract it and follow
`Grain/START_HERE.md`. No commit, upload or academic submission is performed.

## ToupCam SDK capture (Linux x64)

**Optional diagnostics only:** open `/?camera=1` explicitly to reveal these
controls. The standard submitted workflow is photo-only, not live acquisition.

The native SDK runs in the local Python backend, not inside the browser. ToupLite
is not required. The existing browser-camera method remains available separately.

Install the official SDK ZIP once, from this project directory:

```bash
.venv/bin/python install_toupcam.py ../toupcamsdk.20261122.zip
```

Only `python/toupcam.py` and `linux/x64/libtoupcam.so` are extracted into
`~/.local/share/isv-toupcam/`. No system packages or permissions are changed.
`TOUPCAM_SDK_DIR` can override that directory for both installer and backend.
The vendor runtime is not copied into the repository or served to the browser.

Restart `web_app.py`, refresh the dashboard, select **ToupCam SDK**, then use
**Detect cameras**, select the exact camera and **Start live camera**. Discovery
does not open the camera. SDK capture selects the largest native resolution
(2592 × 1944 on UCMOS05100KPA). Frames retain that resolution through JPEG transport,
analysis, ROI, auto-threshold and snapshot
paths; only rendered analysis previews may be resized. Full-resolution processing
is slower than 640 × 480 and pixel-area thresholds may need retuning. Counts remain
per-frame, not cumulative. Camera API limits remain bounded to 4096px per side,
16 megapixels and a 24MiB request body. Stop/photo selection/page exit
release capture; the backend also closes idle capture after 15 seconds without
frame requests (including a long ROI drag or a background-tab pause).

If USB is visible but opening fails, close ToupLite/other capture apps first. If
permissions are the issue, an administrator can install the supplied restricted
rule for the observed camera `0547:6512`:

```bash
sudo install -m 644 dokumentasi/70-isv-toupcam.rules /etc/udev/rules.d/70-isv-toupcam.rules
sudo udevadm control --reload-rules
```

Then unplug/replug the camera. This grants the active desktop user and `video`
group access to this model; it does not make all ToupTek devices world-writable.
The rule may need a separate reviewed entry if the camera uses another USB ID.
Do not run the web server as root.

Verification without hardware:

```bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m tests.camera_browser_smoke
.venv/bin/python -m tests.sdk_browser_smoke
```

SDK driver tests replace only the hardware handle; HTTP/OpenCV processing stays
real. Browser SDK tests simulate the SDK HTTP capture seam. These verify software
behavior, not successful acquisition from a physical microscope. That final check
requires the connected camera and sufficient USB permissions.

## Repository layout

All paths below are relative to this `Project` directory.

| Location | Purpose |
| --- | --- |
| `web_app.py` | Local server and dashboard API |
| `particle_counter.py` | Shared analysis, exports, optional desktop UI |
| `web/` | HTML, CSS, plain JavaScript |
| `tests/` | Unit/API tests and optional browser workflow test |
| `docs/` | Assignment rules and verification history |
| `dokumentasi/` | Photo settings, experiment notes, screenshots |
| `data/` | Local development datasets; generated/raw data ignored by Git |
| `outputs/` | Generated analysis exports; ignored by Git |

Original photos, the assignment DOCX, and the friend's `UAS_ISV` folder remain outside this app folder and are unchanged.

## Test

Run from this `Project` directory with the environment activated:

```bash
.venv/bin/python -m unittest discover -s tests -v
node --check web/app.js
.venv/bin/python -m tests.submission_browser_smoke
```

With the dashboard server running on port 8765, the optional browser test is:

```bash
.venv/bin/python -m tests.browser_smoke
```

It requires the already-installed Playwright testing package and Chromium.
It saves a test analysis and updates the dashboard screenshot.

The independent camera browser check starts its own temporary server and uses a
synthetic video stream instead of a physical camera. It requires the same browser tools:

```bash
.venv/bin/python -m tests.camera_browser_smoke
```

## Limits

### Robust detection mode

Refresh the dashboard: a new photo first requests **Auto choose mode & threshold**,
then analyzes with the recommended settings. It no longer first analyzes every
photo at forced Robust 127. The selector displays the actual chosen mode. The
explicit Auto choose button can repeat this search; **Auto starting threshold**
only adjusts the currently selected mode. Manual edits win over delayed responses.
Standard preserves the previous algorithm for comparison. Standard and Robust
retain separate thresholds per photo for this session, not across reloads.

Mode selection evaluates up to 14 deterministic candidates on a ROI of at most
768px per side, with area scaling and original-pixel smoothing, followed by a
full-resolution check of the winner. It scores plausible body area, shape,
foreground coverage, neighboring-mask stability, rejected specks and unresolved
groups—not the largest detected count. Its score is **not a probability of
correctness**. Low-evidence scenes still require manual review, and the selected
mode is only the best heuristic candidate among those tried, not a scientific optimum.
The original image, minimum-area setting and smoothing selection remain unchanged.
Review-table display is capped at 200 rows while totals remain exact.

Regression: `.venv/bin/python -m tests.auto_detection_browser_smoke`.

Robust normalizes foreground contrast using a broad morphological background
estimate and bounded local gain, then applies the adjustable threshold. Its
0–255 threshold is **normalized contrast**, not Standard's raw grayscale value;
do not copy threshold 30 between modes and expect equivalent masks. Auto uses
the selected mode, foreground polarity and ROI. Threshold 255 is empty in robust.

Suspected merged groups are split only if connected distance cores and shape,
area balance and coverage checks support the split. Long isolated grains are not
split merely because they have several local distance maxima. Yellow outlines
are unresolved groups withheld from counts; red outlines are rejected regions;
green outlines are accepted candidates, not verified grains. Review regions
include rejected small/background/border regions as well as uncertain groups,
so review count is neither a missing-grain count nor an amount to add to detections.
The collapsible review list separates uncertain groups and rejections, giving
reasons and bounding boxes in original-image pixels without changing the ROI.

Exports retain mode and review-region reasons in `summary.json`. Split contours
can lose area along watershed boundaries; area histograms are algorithm-dependent
projected areas, not a calibrated physical measurement. No manual split/merge
editor or automatic exposure locking has been added in this implementation.

Background and gain fields are estimated on a grid with a maximum side of 256px;
segmentation, measurements and saved masks stay full-resolution. The broader
background footprint tolerates larger grains, but grains wider than half the ROI
and dense foreground with no exposed background remain limitations. Connected
cores are checked at 65%, 75% and 85% of maximum distance, supporting at most eight
lobes while keeping the shape/area/coverage gates. Side-by-side or occluded groups
may still remain unresolved rather than being forced into a count.

The supplied 1446 × 1600 photo took about 0.19 seconds for Auto plus analysis in
one verification on this machine (timing excludes HTTP/previews and is not an SLA).
Robust exports identify algorithm version `bounded-flatfield-connected-cores-v2`.

Run `.venv/bin/python -m tests.robust_browser_smoke` for the mode/UI/export
regression. See `docs/SEGMENTATION_VALIDATION.md` for comparison and manual
reference procedures; passing synthetic tests does not establish real-sample accuracy.

Detection includes conservative shape rejection: solidity below 0.55,
compactness below 0.08, or foreground coverage below 0.35 inside an external
contour is excluded. The dashboard reports these exclusions separately from
boundary exclusions, and exports record the filter settings. This reduces
branching floor texture and sparse bright rings, but does not identify rice
semantically. Smooth bright floor patches can still pass; irregular or touching
grains can be rejected. Inspect masks and use an ROI to exclude background.

- Counts are accepted connected contours, not validated grain totals.
- Touching grains can merge; background texture can cause false detections.
- Boundary-touching objects are excluded.
- Areas are uncalibrated projected contour areas in px², not mm².
- No manual-reference accuracy study or physical calibration has been completed.
- Local use only; do not expose this server publicly.

Assignment requirements: [docs/RULES.md](docs/RULES.md).
Current verification: [docs/FINAL_VERIFICATION.md](docs/FINAL_VERIFICATION.md).
Historical verification: [docs/VERIFICATION.md](docs/VERIFICATION.md).
Use this README for current launch and test commands. The verification document
is a historical record; references to retired helper scripts are not current instructions.