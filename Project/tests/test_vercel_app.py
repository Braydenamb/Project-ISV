import base64
import hashlib
import io
import json
import os
import sys
import types
import unittest
from unittest.mock import patch

import cv2
import numpy as np
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
# psycopg is supplied by requirements-vercel; keep unit tests runnable without a DB wheel.
import importlib.util
if importlib.util.find_spec("psycopg") is None:
    fake = types.ModuleType("psycopg")
    fake.connect = lambda *args, **kwargs: None
    sys.modules["psycopg"] = fake

from api import index


class FakeCursor:
    def __init__(self, db): self.db = db
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def execute(self, query, params=()):
        q = " ".join(query.split()).lower()
        if q.startswith("insert into grain_photos"):
            self.db.photos[params[0]] = params[1:]
        elif q.startswith("insert into grain_exports"):
            self.db.exports[params[0]] = params[1:]
        elif q.startswith("select id,name,image from grain_photos"):
            self.rows = [(i, v[1], v[2]) for i, v in self.db.photos.items() if v[0] == params[0]]
        elif q.startswith("select name,image from grain_photos"):
            v = self.db.photos.get(params[0]); self.rows = [(v[1], v[2])] if v and v[0] == params[1] else []
        elif q.startswith("select bytes from grain_exports"):
            v = self.db.exports.get(params[0]); self.rows = [(v[1],)] if v and v[0] == params[1] else []
        else: self.rows = []
        return self
    def fetchall(self): return self.rows
    def fetchone(self): return self.rows[0] if self.rows else None

class FakeDB:
    photos = {}
    exports = {}
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def execute(self, query, params=()): return FakeCursor(self).execute(query, params)


class VercelAPITest(unittest.TestCase):
    def setUp(self):
        FakeDB.photos, FakeDB.exports = {}, {}
        self.db = patch.object(index, "database", FakeDB)
        self.db.start()
        self.client = TestClient(index.app, base_url="https://testserver")
        self.client.headers.update({"origin": "https://testserver", "sec-fetch-site": "same-origin"})
        self.client.post("/api/session")

    def tearDown(self):
        self.client.close(); self.db.stop()

    def upload(self):
        image = np.full((80, 100, 3), 255, np.uint8)
        cv2.ellipse(image, (40, 40), (8, 18), 25, 0, 360, (0, 0, 0), -1)
        raw = cv2.imencode(".png", image)[1].tobytes()
        data = "data:image/png;base64," + base64.b64encode(raw).decode()
        response = self.client.post("/api/upload", json={"name": "sample.png", "data_url": data})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["photo"]["id"]

    def test_session_cookie_upload_analysis_image_and_owner_isolation(self):
        cookie = self.client.cookies.get(index.TOKEN_COOKIE)
        self.assertTrue(cookie and len(cookie) >= 40)
        self.assertTrue(self.client.cookies.get(index.TOKEN_COOKIE))
        upload_id = self.upload()
        self.assertEqual(self.client.get("/api/photos").json()["photos"][0]["id"], upload_id)
        result = self.client.post("/api/analyze", json={"id": upload_id, "threshold": 127, "min_area": 1, "blur": 0})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertIn("result_overlay", result.json()["images"])
        self.assertEqual(self.client.get("/api/image", params={"id": upload_id}).status_code, 200)
        token_hash = hashlib.sha256(cookie.encode()).hexdigest()
        self.assertEqual(next(iter(FakeDB.photos.values()))[0], token_hash)
        attacker = TestClient(index.app, base_url="https://testserver")
        try:
            attacker.headers.update({"origin": "https://testserver", "sec-fetch-site": "same-origin"})
            self.assertEqual(attacker.get("/api/image", params={"id": upload_id}).status_code, 401)
            attacker.post("/api/session")
            self.assertEqual(attacker.get("/api/photos").json()["photos"], [])
            self.assertEqual(attacker.get("/api/image", params={"id": upload_id}).status_code, 404)
        finally: attacker.close()

    def test_refresh_keeps_library(self):
        photo_id = self.upload()
        self.client.post('/api/session')
        self.assertEqual(self.client.get('/api/photos').json()['photos'][0]['id'], photo_id)

    def test_rejects_foreign_write_and_oversized_body(self):
        foreign = self.client.post("/api/upload", headers={"origin": "https://evil.example", "sec-fetch-site": "cross-site"}, json={})
        self.assertEqual(foreign.status_code, 403)
        huge = self.client.post("/api/analyze", content=b" " * (index.MAX_REQUEST + 1), headers={"content-type": "application/json"})
        self.assertEqual(huge.status_code, 400)

    def test_save_export_is_private_and_cookie_native(self):
        photo_id = self.upload()
        response = self.client.post("/api/save", json={"id": photo_id, "threshold": 127, "min_area": 1, "blur": 0})
        self.assertEqual(response.status_code, 200, response.text)
        url = response.json()["download_url"]
        self.assertTrue(url.startswith("/api/download?token="))
        download = self.client.get(url)
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download.content[:2], b"PK")
        attacker = TestClient(index.app)
        try: self.assertEqual(attacker.get(url).status_code, 401)
        finally: attacker.close()


if __name__ == "__main__": unittest.main()
