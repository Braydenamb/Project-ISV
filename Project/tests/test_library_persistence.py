"""Imported photographs remain usable after a server restart."""
import base64
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from web_app import create_server
from web_io import import_photo


class LibraryPersistenceTests(unittest.TestCase):
    def test_import_and_display_name_survive_restart_without_original_folder(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            image = np.full((60, 80, 3), 74, np.uint8)
            encoded = cv2.imencode('.png', image)[1].tobytes()
            data = {'name': 'My measurement.png',
                    'data_url': 'data:image/png;base64,' + base64.b64encode(encoded).decode()}
            first = create_server(root / 'missing-photos', root / 'results', port=0)
            try:
                identifier, name, _ = import_photo(first, data)
                stored = first.photos[identifier]
            finally:
                first.server_close()
            second = create_server(root / 'missing-photos', root / 'results', port=0)
            try:
                self.assertEqual(second.photos, [stored])
                self.assertEqual(second.photo_names[0], name)
                restored = cv2.imread(str(second.photos[0]))
                assert restored is not None
                self.assertTrue(np.array_equal(restored, image))
            finally:
                second.server_close()

    def test_corrupt_import_name_metadata_does_not_prevent_startup(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = root / 'results' / '_imports'
            directory.mkdir(parents=True)
            photo = directory / ('a' * 32 + '.png')
            cv2.imwrite(str(photo), np.zeros((20, 20, 3), np.uint8))
            photo.with_suffix('.json').write_text('not JSON', encoding='utf-8')
            server = create_server(root / 'missing', root / 'results', port=0)
            try:
                self.assertEqual(server.photos, [photo])
                self.assertEqual(server.photo_names[0], photo.name)
            finally:
                server.server_close()
