"""Real HTTP and OpenCV pipeline, with only the physical SDK handle replaced."""
import base64
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from tests.test_toup_camera import FakeHandle, fake_sdk
from toup_camera import ToupCamera
from web_app import create_server


class SDKWebTests(unittest.TestCase):
    def test_sdk_frames_flow_through_analysis_and_snapshot_and_release(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            handle = FakeHandle()
            sdk = fake_sdk(handle)
            sdk.Toupcam.Version = staticmethod(lambda: b"test-sdk")
            camera = ToupCamera(sdk=sdk)
            server = create_server(root, root / "output", 0, sdk_camera=camera)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            address = f"http://127.0.0.1:{server.server_port}"
            def request(path, body=None, origin=None):
                headers = {} if origin is None else {"Origin": origin}
                data = None if body is None else json.dumps(body).encode()
                with urlopen(Request(address + path, data=data, headers=headers), timeout=5) as response:
                    return json.load(response)
            try:
                self.assertEqual(request("/api/sdk/devices")["devices"][0]["id"], "exact")
                self.assertIsNone(camera.handle)  # discovery must not open capture
                for path, body in [("/api/sdk/start", {"id": "exact"}), ("/api/sdk/stop", {}), ("/api/sdk/frame", None)]:
                    with self.assertRaises(HTTPError) as error:
                        request(path, body, "https://foreign.example")
                    self.assertEqual(error.exception.code, 403)
                    error.exception.close()
                with self.assertRaises(HTTPError) as error:
                    request("/api/sdk/start", {"id": "missing"})
                self.assertEqual(error.exception.code, 503)
                error.exception.close()
                request("/api/sdk/start", {"id": "exact"})
                frame = request("/api/sdk/frame")["frame"]
                self.assertGreater(len(base64.b64decode(frame.split(",")[1])), 0)
                body = {"frame": frame, "threshold": 127, "blur": 0, "min_area": 30}
                result = request("/api/camera/analyze", body)
                self.assertEqual((result["width"], result["height"]), (2003, 1400))
                saved = request("/api/camera/save", body)
                self.assertTrue((Path(saved["output"]) / "original.png").exists())
                self.assertTrue(request("/api/sdk/stop", {})["stopped"])
                self.assertTrue(handle.closed)
                request("/api/sdk/start", {"id": "exact"})
                handle.closed = False
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
            self.assertTrue(handle.closed)  # server shutdown releases camera too
