"""Install the vendor-provided Linux x64 runtime into this user's data directory."""
import argparse
import os
from pathlib import Path
import platform
import zipfile


def install(archive, target):
    """Extract explicitly named files, never arbitrary paths from a supplied ZIP."""
    with zipfile.ZipFile(archive) as sdk:
        names = {"toupcam.py": "python/toupcam.py", "libtoupcam.so": "linux/x64/libtoupcam.so"}
        if any(name not in sdk.namelist() for name in names.values()):
            raise ValueError("Not a complete ToupCam SDK ZIP: Linux x64 library or Python wrapper missing")
        contents = {name: sdk.read(source) for name, source in names.items()}
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)
    for name, content in contents.items():
        temporary = target / (name + ".installing")
        temporary.write_bytes(content)
        temporary.replace(target / name)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--target", type=Path, default=Path(os.environ.get("TOUPCAM_SDK_DIR", str(Path.home() / ".local/share/isv-toupcam"))))
    args = parser.parse_args()
    if platform.system() != "Linux" or platform.machine() not in ("x86_64", "amd64"):
        parser.error("This installer selects Linux x64 only")
    print("Installed SDK runtime:", install(args.archive, args.target))
    print("USB access may need the restricted udev rule documented in README.md. No system permissions were changed.")
