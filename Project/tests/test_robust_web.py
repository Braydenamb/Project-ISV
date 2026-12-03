"""Detection-mode propagation through HTTP, including exports and auto threshold."""
import base64
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import cv2
import numpy as np

from web_app import parameters, create_server


class RobustWebTests(unittest.TestCase):
    def test_robust_auto_threshold_matches_inverted_foreground(self):
        from particle_counter import starting_threshold
        image = np.full((180, 240, 3), 8, np.uint8)
        cv2.ellipse(image, (80, 80), (24, 9), 20, 0, 360, (55, 55, 55), -1)
        self.assertEqual(starting_threshold(image, 3, mode="robust"),
                         starting_threshold(255 - image, 3, mode="robust", invert=True))

    def test_mode_validation_and_default(self):
        self.assertEqual(parameters({})["mode"], "classic")
        self.assertEqual(parameters({"mode": "robust"})["mode"], "robust")
        for invalid in (None, [], {}, "unknown", 1):
            with self.assertRaises(ValueError):
                parameters({"mode": invalid})

    def test_robust_photo_camera_auto_and_export(self):
        from particle_counter import starting_threshold
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = np.full((180, 240, 3), 8, np.uint8)
            cv2.ellipse(image, (80, 80), (24, 9), 20, 0, 360, (55, 55, 55), -1)
            cv2.imwrite(str(root / "sample.png"), image)
            frame = "data:image/jpeg;base64," + base64.b64encode(cv2.imencode(".jpg", image)[1]).decode()
            server = create_server(root, root / "output", 0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"
            def post(path, body):
                with urlopen(Request(base + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}), timeout=15) as response:
                    return json.load(response)
            try:
                body = {"id": 0, "mode": "robust", "threshold": 30, "min_area": 30, "blur": 3}
                for endpoint, extra in [("/api/analyze", {}), ("/api/camera/analyze", {"frame": frame})]:
                    result = post(endpoint, {**body, **extra})
                    self.assertEqual(result["mode"], "robust")
                    self.assertIsInstance(result["review_regions"], list)
                    self.assertEqual(result["review_count"], len(result["review_regions"]))
                    self.assertGreater(len(result["particles"]), 0)
                automatic = post("/api/auto", body)
                self.assertEqual(automatic["threshold"], starting_threshold(image, 3, mode="robust"))
                for endpoint, extra in [("/api/save", {}), ("/api/camera/save", {"frame": frame})]:
                    saved = post(endpoint, {**body, **extra})
                    summary = json.loads((Path(saved["output"]) / "summary.json").read_text())
                    self.assertEqual(summary["mode"], "robust")
                    self.assertIn("review_regions", summary)
                with self.assertRaises(HTTPError) as error:
                    post("/api/analyze", {**body, "mode": "bogus"})
                self.assertEqual(error.exception.code, 400)
                error.exception.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
