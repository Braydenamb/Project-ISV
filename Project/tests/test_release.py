"""Release packaging tests: portable, inspectable, and no private datasets."""
import hashlib
import importlib.util

import json
from pathlib import Path
import tempfile
import unittest
import zipfile

import cv2

ROOT = Path(__file__).resolve().parents[1]


class ReleaseTests(unittest.TestCase):
    def builder(self):
        path = ROOT / 'build_submission.py'
        self.assertTrue(path.is_file(), 'The submission builder has not been implemented')
        spec = importlib.util.spec_from_file_location('submission_builder', path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_portable_archive_has_demo_and_integrity_manifest_without_private_data(self):
        builder = self.builder()
        with tempfile.TemporaryDirectory() as temporary:
            archive = Path(temporary) / 'release.zip'
            builder.build_archive(ROOT, archive)
            with zipfile.ZipFile(archive) as bundle:
                names = set(bundle.namelist())
                self.assertIn('Grain/Project/web_app.py', names)
                self.assertIn('Grain/Project/web/app.js', names)
                self.assertIn('Grain/START_HERE.md', names)
                self.assertIn('Grain/foto/SYNTHETIC-demo-12-particles.png', names)
                self.assertFalse(any('/.venv/' in name or '/outputs/' in name or '/data/' in name for name in names))
                self.assertFalse(any('WhatsApp' in name or name.endswith(('.so', '.env')) for name in names))
                manifest = json.loads(bundle.read('Grain/manifest.json'))
                self.assertEqual(manifest['scope'], 'software_only')
                self.assertEqual(manifest['demo']['kind'], 'synthetic')
                self.assertEqual(set(manifest['sha256']), names - {'Grain/manifest.json'})
                for name, expected in manifest['sha256'].items():
                    self.assertEqual(hashlib.sha256(bundle.read(name)).hexdigest(), expected)
                from particle_counter import analyze
                import numpy as np
                image = cv2.imdecode(np.frombuffer(bundle.read('Grain/foto/SYNTHETIC-demo-12-particles.png'), np.uint8), cv2.IMREAD_COLOR)
                result = analyze(image, threshold=127, min_area=30, blur=5)
                self.assertEqual(len(result['particles']), 12)

    def test_packager_refuses_symlinked_source(self):
        builder = self.builder()
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            source = folder / 'Project'
            (source / 'web').mkdir(parents=True)
            (source / 'README.md').write_text('Local test project', encoding='utf-8')
            (source / 'web_app.py').symlink_to(ROOT / 'web_app.py')
            with self.assertRaisesRegex(ValueError, 'symlink'):
                builder.build_archive(source, folder / 'release.zip')


if __name__ == '__main__':
    unittest.main()
