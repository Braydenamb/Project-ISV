import tempfile
import unittest
import zipfile
from pathlib import Path


class InstallTests(unittest.TestCase):
    def test_extracts_only_linux_x64_runtime_and_validates_before_write(self):
        from install_toupcam import install
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "sdk.zip"
            with zipfile.ZipFile(archive, "w") as sdk:
                sdk.writestr("python/toupcam.py", "# test wrapper")
                sdk.writestr("linux/x64/libtoupcam.so", b"test library")
                sdk.writestr("../../outside", "bad")
            target = root / "runtime"
            install(archive, target)
            self.assertEqual(sorted(p.name for p in target.iterdir()), ["libtoupcam.so", "toupcam.py"])
            self.assertEqual((target / "libtoupcam.so").read_bytes(), b"test library")
            with zipfile.ZipFile(archive, "w") as sdk:
                sdk.writestr("python/toupcam.py", "# incomplete")
            with self.assertRaises(ValueError):
                install(archive, target)
            self.assertEqual((target / "toupcam.py").read_text(), "# test wrapper")
