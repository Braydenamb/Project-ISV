"""HTTP contract for automatic mode/threshold recommendation."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import cv2
import numpy as np

from web_app import create_server


class RecommendationWebTests(unittest.TestCase):
    def test_recommendation_mode_threshold_and_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = np.zeros((160, 240, 3), np.uint8)
            cv2.ellipse(image, (120, 80), (28, 9), 25, 0, 360, (140, 140, 140), -1)
            cv2.imwrite(str(root / "sample.png"), image)
            server = create_server(root, root / "outputs", 0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            address = f"http://127.0.0.1:{server.server_port}"
            def post(path, body, origin=None):
                headers = {"Content-Type": "application/json"}
                if origin:
                    headers["Origin"] = origin
                with urlopen(Request(address + path, data=json.dumps(body).encode(), headers=headers), timeout=20) as response:
                    return json.load(response)
            try:
                result = post("/api/recommend", {"id": 0, "min_area": 50, "blur": 3})
                self.assertIn(result["mode"], ("classic", "robust"))
                self.assertIsInstance(result["threshold"], int)
                self.assertTrue(0 <= result["threshold"] <= 255)
                self.assertEqual(result["min_area"], 50)
                self.assertEqual(result["blur"], 3)
                self.assertTrue(result["auto_selection"]["reason"])
                self.assertGreaterEqual(len(result["auto_selection"]["candidates"]), 2)
                analysis = post("/api/analyze", {"id": 0, "mode": result["mode"], "threshold": result["threshold"], "min_area": 50, "blur": 3})
                self.assertEqual(len(analysis["particles"]), 1)
                self.assertFalse((root / "outputs").exists())
                for invalid in ({"id": 99}, {"id": 0, "roi": [-1, 0, 20, 20]}, {"id": 0, "roi": [0, 0, 500, 500]}, {"id": 0, "blur": 2}, {"id": 0, "min_area": -5}):
                    with self.assertRaises(HTTPError) as error:
                        post("/api/recommend", invalid)
                    self.assertEqual(error.exception.code, 400)
                    error.exception.close()
                with self.assertRaises(HTTPError) as error:
                    post("/api/recommend", {"id": 0}, "https://foreign.example")
                self.assertEqual(error.exception.code, 403)
                error.exception.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
