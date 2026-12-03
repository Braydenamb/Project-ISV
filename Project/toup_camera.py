"""Optional Linux ToupCam SDK adapter. SDK binaries live outside the repository."""
import importlib.util
import base64
import ctypes
import os
from pathlib import Path
import threading
import time

import cv2
import numpy as np


class CameraError(RuntimeError):
    """Actionable native camera failure."""


class ToupCamera:
    def __init__(self, sdk=None, idle_seconds=15):
        self.sdk = sdk
        self.handle = None
        self.lock = threading.RLock()
        self.idle_seconds = idle_seconds
        self.timer = None
        self.last_used = 0
        self.buffer = None

    def _sdk(self):
        if self.sdk is None:
            root = Path(os.environ.get("TOUPCAM_SDK_DIR", str(Path.home() / ".local/share/isv-toupcam")))
            try:
                spec = importlib.util.spec_from_file_location("isv_toupcam_sdk", root / "toupcam.py")
                if spec is None or spec.loader is None:
                    raise ImportError("Cannot load toupcam.py")
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                module.Toupcam.Version()  # Fail early on missing/incompatible native libraries.
                self.sdk = module
            except (OSError, ImportError) as error:
                raise CameraError("ToupCam SDK unavailable. Run install_toupcam.py with the SDK ZIP. " + str(error)) from error
        return self.sdk

    def devices(self):
        with self.lock:
            sdk = self._sdk()
            try:
                version = sdk.Toupcam.Version()
                if isinstance(version, bytes):
                    version = version.decode("ascii", errors="replace")
                return {"devices": [{"id": c.id, "name": c.displayname} for c in sdk.Toupcam.EnumV2()], "version": version}
            except Exception as error:
                raise CameraError("SDK discovery failed: " + str(error)) from error

    def _touch(self):
        self.last_used = time.monotonic()
        if self.timer:
            self.timer.cancel()
        self.timer = threading.Timer(self.idle_seconds, self._expire)
        self.timer.daemon = True
        self.timer.start()

    def _expire(self):
        with self.lock:
            if time.monotonic() - self.last_used >= self.idle_seconds:
                self.stop()

    def start(self, identifier):
        with self.lock:
            if not isinstance(identifier, str) or not identifier:
                raise CameraError("Select a ToupCam SDK camera first")
            if self.handle is not None:
                raise CameraError("SDK camera already in use. Stop capture before starting again")
            sdk = self._sdk()
            try:
                devices = sdk.Toupcam.EnumV2()
            except Exception as error:
                raise CameraError("SDK discovery failed: " + str(error)) from error
            device = next((c for c in devices if c.id == identifier), None)
            if device is None:
                raise CameraError("Selected SDK camera is disconnected. Connect USB and Detect cameras again")
            try:
                self.handle = sdk.Toupcam.Open(identifier)
                if not self.handle:
                    raise CameraError("Cannot open SDK camera. Check USB permissions and close ToupLite or other capture apps")
                # Preserve the largest native resolution for analysis and snapshots.
                sizes = list(device.model.res)
                index = max(range(len(sizes)), key=lambda i: sizes[i].width * sizes[i].height)
                self.handle.put_eSize(index)
                self.handle.put_Option(sdk.TOUPCAM_OPTION_BYTEORDER, 1)  # OpenCV requires BGR.
                self.width, self.height = self.handle.get_Size()
                if not 0 < self.width * self.height <= 100_000_000:
                    raise CameraError("Invalid SDK image dimensions")
                self.buffer = ctypes.create_string_buffer(self.width * self.height * 3)
                self.handle.StartPullModeWithCallback(None, None)
                self._touch()
                return {"width": self.width, "height": self.height}
            except Exception as error:
                self.stop()
                if isinstance(error, CameraError):
                    raise
                raise CameraError("SDK camera startup failed: " + str(error)) from error

    def frame(self):
        with self.lock:
            if self.handle is None or self.buffer is None:
                raise CameraError("SDK capture is stopped. Start live camera again")
            try:
                # Explicit tightly packed pitch: odd widths must not introduce DIB padding.
                self.handle.WaitImageV4(2000, self.buffer, 0, 24, self.width * 3, None)
                image = np.frombuffer(self.buffer, np.uint8).reshape(self.height, self.width, 3)

                ok, jpeg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 85])
                if not ok:
                    raise CameraError("Could not encode SDK frame")
                self._touch()
                return {"frame": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")}
            except Exception as error:
                self.stop()
                raise CameraError("SDK capture failed; check USB connection. " + str(error)) from error

    def stop(self):
        with self.lock:
            if self.timer:
                self.timer.cancel()
                self.timer = None
            if self.handle is not None:
                handle = self.handle
                self.handle = None
                self.buffer = None
                handle.Close()
