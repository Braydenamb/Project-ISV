"""HTTP contract and hostile-input regressions; no browser required."""
import base64
from http.client import HTTPConnection
import json
from pathlib import Path
import struct
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlparse
import io
import zipfile

import cv2
import numpy as np
from web_app import create_server


class SubmissionBackendTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.image = np.zeros((100, 160, 3), np.uint8)
        cv2.rectangle(self.image, (20, 20), (40, 40), (255, 255, 255), -1)
        cv2.imwrite(str(self.root / 'rice.png'), self.image)
        self.server = create_server(self.root, self.root / 'out', 0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def request(self, path, body=None, headers=None, raw=None):
        connection = HTTPConnection('127.0.0.1', self.server.server_port, timeout=10)
        payload = raw if raw is not None else json.dumps(body).encode() if body is not None else None
        connection.request('POST' if payload is not None else 'GET', path, payload, headers or {})
        response = connection.getresponse()
        status, response_headers, content = response.status, dict(response.getheaders()), response.read()
        connection.close()
        return status, response_headers, json.loads(content) if response_headers.get('Content-Type') == 'application/json' else content

    def data_url(self, extension='.png'):
        mime = 'jpeg' if extension == '.jpg' else 'png'
        return 'data:image/' + mime + ';base64,' + base64.b64encode(cv2.imencode(extension, self.image)[1]).decode()

    def test_uploaded_exif_orientation_is_consistent(self):
        jpeg = cv2.imencode('.jpg', self.image)[1].tobytes()
        exif = b'Exif\0\0II\x2a\0\x08\0\0\0\x01\0\x12\x01\x03\0\x01\0\0\0\x06\0\0\0\0\0\0\0'
        jpeg = jpeg[:2] + b'\xff\xe1' + struct.pack('>H', len(exif) + 2) + exif + jpeg[2:]
        url = 'data:image/jpeg;base64,' + base64.b64encode(jpeg).decode()
        status, _, result = self.request('/api/upload', {'name': 'rotated.jpg', 'data_url': url})
        self.assertEqual(status, 200, result)
        uploaded = result['photo']
        listed = self.request('/api/photos')[2]['photos'][uploaded['id']]
        analyzed = self.request('/api/analyze', {'id': uploaded['id']})[2]
        saved = self.request('/api/save', {'id': uploaded['id']})[2]
        with zipfile.ZipFile(io.BytesIO(self.request(saved['download_url'])[2])) as archive:
            exported = cv2.imdecode(np.frombuffer(archive.read('original.png'), np.uint8), 1)
        sizes = {(uploaded['width'], uploaded['height']), (listed['width'], listed['height']),
                 (analyzed['width'], analyzed['height']), tuple(exported.shape[1::-1])}
        self.assertEqual(len(sizes), 1, sizes)

    def test_body_limits_and_foreign_writes_are_rejected_before_read(self):
        for path in ['/api/upload', '/api/camera/analyze']:
            connection = HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
            connection.putrequest('POST', path)
            connection.putheader('Content-Length', str(24 * 1024 * 1024 + 1))
            connection.endheaders()
            response = connection.getresponse()
            self.assertEqual(response.status, 400)
            response.read()
            connection.close()
        for path in ['/api/upload', '/api/save', '/api/analyze', '/api/auto', '/api/recommend', '/api/sdk/start', '/api/sdk/stop', '/api/camera/save']:
            self.assertEqual(self.request(path, {}, {'Origin': 'https://evil.example'})[0], 403)
            self.assertEqual(self.request(path, {}, {'Sec-Fetch-Site': 'cross-site'})[0], 403)
        self.assertFalse((self.root / 'out').exists())

    def test_full_resolution_export_and_camera_download(self):
        self.image = np.zeros((160, 1500, 3), np.uint8)
        cv2.rectangle(self.image, (20, 20), (40, 40), (255, 255, 255), -1)
        cv2.imwrite(str(self.root / 'rice.png'), self.image)
        status, _, saved = self.request('/api/save', {'id': 0, 'mode': 'robust', 'scale_mm_per_px': 1e6, 'scale_reference': 'upper bound'})
        self.assertEqual(status, 200, saved)
        with zipfile.ZipFile(io.BytesIO(self.request(saved['download_url'])[2])) as archive:
            for filename in ['original.png', 'overlay.png', 'mask.png', 'mask_numbered.png']:
                image = cv2.imdecode(np.frombuffer(archive.read(filename), np.uint8), cv2.IMREAD_UNCHANGED)
                self.assertEqual(image.shape[:2], self.image.shape[:2])
            self.assertEqual(json.loads(archive.read('summary.json'))['mode'], 'robust')
        status, _, camera = self.request('/api/camera/save', {'frame': self.data_url('.jpg')})
        self.assertEqual(status, 200, camera)
        self.assertEqual(self.request(camera['download_url'])[0], 200)

    def test_archives_are_complete_immutable_and_honest(self):
        original = (self.root / 'rice.png').read_bytes()
        body = {'id': 0, 'blur': 0, 'mode': 'classic', 'roi': [5, 5, 100, 80], 'scale_mm_per_px': .1, 'scale_reference': 'ruler'}
        status, _, saved = self.request('/api/save', body)
        self.assertEqual(status, 200, saved)
        self.assertIn('download_url', saved)
        status, headers, content = self.request(saved['download_url'])
        self.assertEqual(status, 200)
        self.assertEqual(headers['Content-Type'], 'application/zip')
        self.assertTrue(headers['Content-Disposition'].startswith('attachment;'))
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            self.assertEqual(set(archive.namelist()), {'original.png', 'overlay.png', 'mask.png', 'mask_numbered.png', 'binary.png', 'particles.csv', 'summary.json', 'histogram.png', 'dashboard.png', 'README.txt'})
            np.testing.assert_array_equal(cv2.imdecode(np.frombuffer(archive.read('original.png'), np.uint8), 1), self.image)
            self.assertEqual(cv2.imdecode(np.frombuffer(archive.read('overlay.png'), np.uint8), 1).shape, self.image.shape)
            summary = json.loads(archive.read('summary.json'))
            self.assertFalse(summary['calibrated'])
            self.assertEqual(summary['unit'], 'px2')
            self.assertEqual(summary['mode'], 'classic')
            self.assertEqual(summary['roi'], body['roi'])
            self.assertEqual(summary['calibration']['status'], 'user_supplied_unverified')
            self.assertIn('area_mm2', archive.read('particles.csv').decode().splitlines()[0])
            self.assertIn('unverified', archive.read('README.txt').decode().lower())
        status, _, second = self.request('/api/save', {'id': 0, 'threshold': 255})
        self.assertEqual(status, 200)
        self.assertNotEqual(saved['download_url'], second['download_url'])
        self.assertEqual(self.request(saved['download_url'])[2], content)
        self.assertEqual((self.root / 'rice.png').read_bytes(), original)
        with zipfile.ZipFile(io.BytesIO(self.request(second['download_url'])[2])) as archive:
            self.assertNotIn('area_mm2', archive.read('particles.csv').decode().splitlines()[0])
            self.assertNotIn('calibration', json.loads(archive.read('summary.json')))
        self.assertEqual(self.request(saved['download_url'], headers={'Origin': 'https://evil.example'})[0], 403)
        for query in ['', '?token=../../rice.png', '?token=invalid', '?path=/etc/passwd']:
            self.assertEqual(self.request('/api/download' + query)[0], 404)

    def test_scale_is_explicit_unverified_and_legacy_is_unchanged(self):
        body = {'id': 0, 'blur': 0}
        legacy = self.request('/api/analyze', body)[2]
        self.assertNotIn('calibration', legacy)
        self.assertNotIn('area_mm2', legacy['particles'][0])
        status, _, converted = self.request('/api/analyze', {**body, 'scale_mm_per_px': .1, 'scale_reference': 'ruler in same plane'})
        self.assertEqual(status, 200)
        self.assertEqual(converted['calibration'], {'mm_per_px': .1, 'reference': 'ruler in same plane', 'status': 'user_supplied_unverified'})
        self.assertAlmostEqual(converted['particles'][0]['area_mm2'], 4)
        self.assertEqual(converted['particles'][0]['area_px2'], 400)
        self.assertEqual(converted['histogram'], legacy['histogram'])
        for scale in [0, -1, True, '1', None, float('nan'), float('inf'), 1000001, 10 ** 1000]:
            with self.subTest(scale=scale):
                status, _, error = self.request('/api/analyze', {**body, 'scale_mm_per_px': scale, 'scale_reference': 'ruler'})
                self.assertEqual(status, 400, error)
        for reference in ['', ' ' * 10, 'x' * 201, None, 1]:
            self.assertEqual(self.request('/api/save', {**body, 'scale_mm_per_px': 1, 'scale_reference': reference})[0], 400)

    def test_raster_guards_before_native_decode(self):
        png_bomb = b'\x89PNG\r\n\x1a\n' + struct.pack('>I', 13) + b'IHDR' + struct.pack('>II', 50000, 100) + b'\x08\x02\0\0\0' + b'\0' * 4
        jpeg_bomb = b'\xff\xd8\xff\xc0\x00\x11\x08' + struct.pack('>HH', 50000, 100) + b'\x03' + b'\0' * 9
        for mime, raw in [('png', png_bomb), ('jpeg', jpeg_bomb), ('png', b'<svg/>'), ('jpeg', b'not jpeg')]:
            with self.subTest(mime=mime, raw=raw), patch('web_io.cv2.imdecode', side_effect=AssertionError('decoder must not run')):
                status, _, result = self.request('/api/upload', {'name': 'x.png', 'data_url': 'data:image/' + mime + ';base64,' + base64.b64encode(raw).decode()})
                self.assertEqual(status, 400, result)
        for url in ['data:image/svg+xml;base64,PHN2Zy8+', 'data:image/png;base64,!!!!', 'data:image/png;base64,', self.data_url().replace('image/png', 'image/jpeg')]:
            self.assertEqual(self.request('/api/upload', {'name': 'x.png', 'data_url': url})[0], 400)
        self.assertEqual(len(self.server.photos), 1)

    def test_corrupt_list_unknown_routes_and_json_errors(self):
        (self.root / 'rice.png').write_bytes(b'broken')
        status, _, result = self.request('/api/photos')
        self.assertEqual(status, 200)
        self.assertEqual(result['photos'], [])
        self.assertTrue(result['warnings'])
        self.assertEqual(len(self.server.photos), 1)
        self.assertEqual(self.request('/api/analyze', {'id': 0})[0], 400)
        self.assertEqual(self.request('/api/missing', {})[0], 404)
        self.assertEqual(self.request('/api/analyze', raw=b'{')[0], 400)
        self.assertEqual(self.request('/api/analyze', raw=b'\xff')[0], 400)
        self.assertEqual(self.request('/api/image')[0], 400)

    def test_upload_keeps_originals_and_stable_ids(self):
        original = (self.root / 'rice.png').read_bytes()
        for extension in ('.png', '.jpg'):
            status, _, result = self.request('/api/upload', {'name': '../../evil\\rice' + extension, 'data_url': self.data_url(extension)})
            self.assertEqual(status, 200, result)
            photo = result['photo']
            self.assertEqual((photo['width'], photo['height']), (160, 100))
            self.assertNotIn('/', photo['name'])
            self.assertNotIn('\\', photo['name'])
            path = self.server.photos[photo['id']]
            self.assertEqual(path.parent, self.root / 'out' / '_imports')
            self.assertEqual(len(path.stem), 32)
        self.assertEqual((self.root / 'rice.png').read_bytes(), original)
        photos = self.request('/api/photos')[2]['photos']
        self.assertEqual([p['id'] for p in photos], [0, 1, 2])
        self.assertEqual(photos[1]['name'], self.server.photo_names[1])
        self.assertEqual(photos[0]['width'], 160)
