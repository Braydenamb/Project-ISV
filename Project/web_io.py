"""Bounded raster input and export utilities for the loopback dashboard."""
import base64
import binascii
import math
import json
import re
import struct
import zipfile
from uuid import uuid4

import cv2
import numpy as np

MAX_BODY = 24 * 1024 * 1024
MAX_RAW = 18 * 1024 * 1024


def safe_name(name, fallback='photo.png'):
    if not isinstance(name, str):
        raise ValueError('Photo name must be a string')
    name = name.replace('\\', '/').rsplit('/', 1)[-1]
    return re.sub(r'[^A-Za-z0-9._ -]', '_', name)[:120].strip(' .') or fallback


def raster_dimensions(raw, mime):
    """Read dimensions before calling a native image decompressor."""
    width = height = 0
    if mime == 'png' and raw.startswith(b'\x89PNG\r\n\x1a\n'):
        if len(raw) < 33 or raw[8:16] != b'\x00\x00\x00\rIHDR':
            raise ValueError('Invalid PNG header')
        width, height = struct.unpack('>II', raw[16:24])
    elif mime == 'jpeg' and raw.startswith(b'\xff\xd8'):
        pos = 2
        parsed = False
        while pos < len(raw):
            if raw[pos] != 255:
                break
            while pos < len(raw) and raw[pos] == 255:
                pos += 1
            if pos >= len(raw):
                break
            marker = raw[pos]
            pos += 1
            if marker in (0xD9, 0xDA):
                break
            if marker == 0x01 or 0xD0 <= marker <= 0xD7:
                continue
            if pos + 2 > len(raw):
                break
            length = int.from_bytes(raw[pos:pos+2], 'big')
            if length < 2 or pos + length > len(raw):
                break
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                if length >= 8:
                    height, width = struct.unpack('>HH', raw[pos+3:pos+7])
                    parsed = True
                break
            pos += length
        if not parsed:
            raise ValueError('Missing JPEG dimensions')
    else:
        raise ValueError('Content must match a JPEG or PNG raster header')
    if not (0 < width <= 4096 and 0 < height <= 4096 and width * height <= 16_000_000):
        raise ValueError('Image must be at most 4096 pixels per side and 16 megapixels')
    return width, height


def decode_raster(data_url, jpeg_only=False):
    if not isinstance(data_url, str):
        raise ValueError('Expected a JPEG or PNG data URL')
    header, separator, encoded = data_url.partition(',')
    types = {'data:image/jpeg;base64': 'jpeg'}
    if not jpeg_only:
        types['data:image/png;base64'] = 'png'
    if not separator or header not in types:
        raise ValueError('Expected a JPEG camera frame' if jpeg_only else 'Only JPEG and PNG uploads are supported')
    if len(encoded) > ((MAX_RAW + 2) // 3) * 4:
        raise ValueError('Image exceeds 18 MiB limit')
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise ValueError('Invalid image base64 encoding') from None
    if not raw or len(raw) > MAX_RAW:
        raise ValueError('Empty or oversized image')
    dimensions = raster_dimensions(raw, types[header])
    image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
    if image is None or (image.shape[1], image.shape[0]) != dimensions:
        raise ValueError('Image could not be decoded consistently')
    return image, raw, '.jpg' if types[header] == 'jpeg' else '.png'


EXPORT_FILES = ('original.png', 'overlay.png', 'mask.png', 'mask_numbered.png',
                'binary.png', 'particles.csv', 'summary.json', 'histogram.png',
                'dashboard.png', 'README.txt')
EXPORT_README = """PARTICLE COUNTER — REPRODUCIBLE ANALYSIS SNAPSHOT
original.png is the full-resolution decoded input (not a display thumbnail).
summary.json records threshold, blur, invert, ROI, minimum area and selected mode.
Areas are external-contour pixel areas; holes are not subtracted. Histogram: px².
Border particles are excluded. Touching particles may merge; robust splits and
background rejection are heuristics, not validated ground truth or a rice classifier.
Counts and physical measurements are unverified. No accuracy claim is made.
Optional area_mm2 = area_px2 * mm_per_px² is ONLY a user-supplied, unverified
scale derivative; perspective, lens distortion and scale reference are not validated.
The authoritative unit remains px2 and calibrated remains false.
"""


def archive_export(server, destination, image, name):
    # Fixed allowlist: never package arbitrary neighboring files or source paths.
    if not cv2.imwrite(str(destination / 'original.png'), image):
        raise OSError('Could not save original image')
    (destination / 'README.txt').write_text(EXPORT_README, encoding='utf-8')
    directory = server.output / '_downloads'
    directory.mkdir(parents=True, exist_ok=True)
    token = uuid4().hex
    path = directory / (token + '.zip')
    try:
        with zipfile.ZipFile(path, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
            for filename in EXPORT_FILES:
                archive.write(destination / filename, arcname=filename)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    server.downloads[token] = (path, safe_name(name) + '-analysis.zip')
    return '/api/download?token=' + token


def scale_parameters(data):
    if 'scale_mm_per_px' not in data:
        return None
    scale = data['scale_mm_per_px']
    reference = data.get('scale_reference')
    if type(scale) not in (int, float) or not 0 < scale <= 1e6 or not math.isfinite(scale):
        raise ValueError('Scale must be a positive finite mm-per-pixel number at most 1000000')
    if not isinstance(reference, str) or not reference.strip() or len(reference) > 200:
        raise ValueError('Scale reference must be a nonempty string of at most 200 characters')
    return {'mm_per_px': scale, 'reference': reference, 'status': 'user_supplied_unverified'}


def apply_scale(result, calibration):
    if calibration is not None:
        result['calibration'] = calibration
        for particle in result['particles']:
            particle['area_mm2'] = particle['area_px2'] * calibration['mm_per_px'] ** 2


def import_photo(server, data):
    """Store a canonical, re-encoded copy so later readers decode identical pixels."""
    name = safe_name(data.get('name'))
    image, _, _ = decode_raster(data.get('data_url'))
    ok, encoded = cv2.imencode('.png', image)
    if not ok:
        raise ValueError('Image could not be encoded')
    directory = server.output / '_imports'
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (uuid4().hex + '.png')
    with path.open('xb') as stream:
        stream.write(encoded.tobytes())
    try:
        path.with_suffix('.json').write_text(json.dumps({'name': name}), encoding='utf-8')
    except OSError:
        path.unlink(missing_ok=True)
        raise
    identifier = len(server.photos)
    server.photos.append(path)
    server.photo_names[identifier] = name
    return identifier, name, image
