"""Auto threshold must not run segmentation, while retaining ROI validation."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import cv2
import numpy as np

from web_app import create_server


class AutoThresholdTests(unittest.TestCase):
    def test_auto_skips_segmentation_and_rejects_out_of_bounds_roi(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = np.zeros((100, 160, 3), np.uint8)
            cv2.ellipse(image, (80, 50), (22, 8), 0, 0, 360, (70, 70, 70), -1)
            cv2.imwrite(str(root / "sample.png"), image)
            server = create_server(root, root / "out", 0)
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            address = f"http://127.0.0.1:{server.server_port}/api/auto"
            def request(body):
                with urlopen(Request(address, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}), timeout=5) as response:
                    return json.load(response)
            try:
                with patch("web_app.analyze", side_effect=ValueError("Segmentation should not run")) as segmentation:
                    result = request({"id": 0, "mode": "robust", "blur": 3})
                    self.assertIsInstance(result["threshold"], int)
                    segmentation.assert_not_called()
                    for roi in [[-1, 0, 50, 50], [150, 0, 20, 20], [0, 0, 0, 5], [0, 99, 5, 5]]:
                        with self.assertRaises(HTTPError) as error:
                            request({"id": 0, "mode": "robust", "roi": roi})
                        self.assertEqual(error.exception.code, 400)
                        error.exception.close()
            finally:
                server.shutdown()
                server.server_close()
                worker.join()
