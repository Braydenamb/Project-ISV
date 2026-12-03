"""Hardware seam tests; no simulated data is used by the production driver."""
import unittest
import ctypes
import base64
import time
from types import SimpleNamespace
import cv2
import numpy as np


class FakeHandle:
    def __init__(self):
        self.closed = False
        self.fail = False

    def put_eSize(self, index):
        self.index = index

    def put_Option(self, key, value):
        self.option = (key, value)

    def get_Size(self):
        return (2003, 1400) if self.index == 0 else (1001, 700)

    def StartPullModeWithCallback(self, callback, context):
        self.started = True

    def WaitImageV4(self, timeout, buffer, still, bits, pitch, info):
        if self.fail:
            raise RuntimeError("device unplugged")
        self.pitch = pitch
        width, height = self.get_Size()
        image = np.full((height, width, 3), (10, 40, 220), np.uint8)
        ctypes.memmove(buffer, image.tobytes(), image.nbytes)

    def Close(self):
        self.closed = True


def fake_sdk(handle):
    device = SimpleNamespace(id="exact", displayname="Microscope", model=SimpleNamespace(res=[SimpleNamespace(width=2003, height=1400), SimpleNamespace(width=1001, height=700)]))
    class API:
        @staticmethod
        def EnumV2():
            return [device]

        @staticmethod
        def Open(identifier):
            assert identifier == "exact"
            return handle

    return SimpleNamespace(Toupcam=API, TOUPCAM_OPTION_BYTEORDER=42)


class ToupCameraTests(unittest.TestCase):
    def test_enumerates_exact_sdk_ids_without_opening(self):
        from toup_camera import ToupCamera
        class API:
            @staticmethod
            def EnumV2():
                return [SimpleNamespace(id="usb:exact", displayname="UCMOS")]
            @staticmethod
            def Version():
                return b"test-sdk"
        camera = ToupCamera(sdk=SimpleNamespace(Toupcam=API))
        self.assertEqual(camera.devices(), {"devices": [{"id": "usb:exact", "name": "UCMOS"}], "version": "test-sdk"})
        camera.stop()

    def test_capture_full_resolution_preserves_color_and_releases(self):
        from toup_camera import ToupCamera, CameraError
        handle = FakeHandle()
        camera = ToupCamera(sdk=fake_sdk(handle))
        with self.assertRaises(CameraError):
            camera.start("missing")
        self.assertEqual(camera.start("exact"), {"width": 2003, "height": 1400})
        frame = camera.frame()["frame"]
        image = cv2.imdecode(np.frombuffer(base64.b64decode(frame.split(",")[1]), np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(image.shape[:2], (1400, 2003))
        self.assertGreater(int(image[100, 100, 2]), 200)
        self.assertEqual(handle.pitch, 2003 * 3)
        self.assertEqual(handle.option, (42, 1))
        camera.stop()
        camera.stop()
        self.assertTrue(handle.closed)
        with self.assertRaises(CameraError):
            camera.frame()

    def test_capture_failure_and_idle_timeout_release_camera(self):
        from toup_camera import ToupCamera, CameraError
        handle = FakeHandle()
        camera = ToupCamera(sdk=fake_sdk(handle), idle_seconds=0.05)
        camera.start("exact")
        handle.fail = True
        with self.assertRaises(CameraError):
            camera.frame()
        self.assertTrue(handle.closed)
        handle.closed = False
        camera.start("exact")
        time.sleep(0.15)
        self.assertTrue(handle.closed)


if __name__ == "__main__":
    unittest.main()
