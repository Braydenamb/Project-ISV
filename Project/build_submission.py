"""Build a portable software-only submission; never redistribute private photos/SDKs."""
import argparse
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import zipfile

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent
DOCS = ('RULES.md', 'SUBMISSION.md', 'FINAL_VERIFICATION.md',
        'SDK_DIAGNOSTICS.md', 'SEGMENTATION_VALIDATION.md')
START = """# Grain — start here

This is the SOFTWARE component of ISV Topic 10, not the completed academic submission.
It contains source, tests and a clearly labeled generated demonstration image.
No private photographs, vendor camera SDK, virtualenv or previous results are included.

1. Open a terminal in the Project folder.
2. Create an environment: python -m venv .venv
3. Activate it: source .venv/bin/activate (Windows: .venv\\Scripts\\activate)
4. Install: python -m pip install -r requirements.txt
5. Start: python web_app.py
6. Open http://127.0.0.1:8765 if the browser does not open automatically.

The default sample is SYNTHETIC-demo-12-particles.png. It is a program-generated
12-ellipse fixture, not a physical rice experiment or evidence of real-sample accuracy.
Use Import photos for your own JPEG/PNG photographs. Inspect the mask and ROI before
saving. Download results after saving. Shut down with Ctrl+C.

Read Project/README.md and Project/docs/SUBMISSION.md for the full workflow and the
academic completion checklist. Area defaults to px². A user-entered scale is not
validated physical calibration. Physical reference measurements, uncertainty/error
analysis, group details, a final PDF and a setup-to-result demo video remain separate.

See manifest.json for SHA-256 checksums and the actual builder environment. The
provided tested-version file records versions used on the development machine;
installation on another operating system still needs verification. Browser testing
uses optional Playwright/Chromium and is not required to run the application.
"""


def demo_png():
    """Return a labeled-by-filename, 12-ellipse synthetic fixture, not a real sample."""
    image = np.full((640, 900, 3), 28, dtype=np.uint8)
    for row in range(3):
        for column in range(4):
            cv2.ellipse(image, (120 + column * 215, 110 + row * 205),
                        (48, 18), 15 + (row * 4 + column) * 13, 0, 360,
                        (224, 230, 235), -1, cv2.LINE_AA)
    okay, encoded = cv2.imencode('.png', image)
    if not okay:
        raise RuntimeError('Could not create the synthetic demonstration image')
    return encoded.tobytes()


def build_archive(source, destination):
    source, destination = Path(source), Path(destination)
    entries = {'Grain/START_HERE.md': START.encode('utf-8'),
               'Grain/foto/SYNTHETIC-demo-12-particles.png': demo_png()}
    files = list(source.glob('*.py')) + list(source.glob('requirements*.txt'))
    files += [source / 'README.md']
    files += list((source / 'web').glob('*.html'))
    files += list((source / 'web').glob('*.css'))
    files += list((source / 'web').glob('*.js'))
    files += list((source / 'tests').glob('*.py'))
    files += [source / 'docs' / name for name in DOCS]
    for path in sorted(set(files)):
        relative = path.relative_to(source)
        if path.is_symlink() or any(parent.is_symlink() for parent in path.parents if parent != source.parent):
            raise ValueError(f'Refusing symlink in submission sources: {relative}')
        if path.is_file():
            entries[f'Grain/Project/{relative.as_posix()}'] = path.read_bytes()
    manifest = {'scope': 'software_only',
                'demo': {'kind': 'synthetic', 'expected_isolated_ellipses': 12,
                         'physical_accuracy_evidence': False},
                'builder_environment': {'python': platform.python_version(),
                                        'platform': platform.platform()},
                'dependencies': {name: importlib.metadata.version(name)
                                 for name in ('numpy', 'matplotlib', 'opencv-python')},
                'sha256': {name: hashlib.sha256(data).hexdigest()
                           for name, data in sorted(entries.items())}}
    entries['Grain/manifest.json'] = json.dumps(manifest, indent=2).encode('utf-8')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED) as bundle:
        for name, data in sorted(entries.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 12, 3, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            bundle.writestr(info, data)
    return destination


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--destination', type=Path,
                        default=ROOT / 'outputs/releases/grain-submission.zip')
    args = parser.parse_args()
    print(build_archive(ROOT, args.destination).resolve())
