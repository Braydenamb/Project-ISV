"""Local-only HTML workspace for the existing rice-analysis pipeline."""
import argparse
import base64
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import math
from pathlib import Path
from urllib.parse import urlparse, parse_qs
import webbrowser
from uuid import uuid4

import cv2
import numpy as np

from particle_counter import analyze, save_photo, save_result, starting_threshold
from toup_camera import ToupCamera, CameraError
from web_io import MAX_BODY, decode_raster, import_photo, scale_parameters, apply_scale, archive_export

ROOT = Path(__file__).resolve().parent


def initial_photo_threshold(image, reviewed=None):
    """Recover an empty default mask on dark, unreviewed photos only."""
    if reviewed is not None:
        return reviewed
    gray = cv2.GaussianBlur(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    if int(gray.max()) <= 127 and int(gray.max()) > int(gray.min()):
        return starting_threshold(image, blur=5)
    return 127


def camera_image(data):
    return decode_raster(data.get("frame"), jpeg_only=True)[0]


def parameters(data) -> dict:
    threshold = data.get("threshold", 127)
    minimum = data.get("min_area", 30)
    blur = data.get("blur", 5)
    roi = data.get("roi")
    mode = data.get("mode", "classic")
    if not isinstance(mode, str) or mode not in ("classic", "robust"):
        raise ValueError("Detection mode must be classic or robust")
    if type(threshold) is not int or not 0 <= threshold <= 255:
        raise ValueError("Threshold must be an integer from 0 to 255")
    if type(minimum) not in (int, float) or not math.isfinite(minimum) or minimum < 0:
        raise ValueError("Minimum area must be finite and nonnegative")
    if type(blur) is not int or blur not in (0, 3, 5, 7):
        raise ValueError("Invalid smoothing kernel")
    if roi is not None and (not isinstance(roi, list) or len(roi) != 4 or any(type(v) is not int for v in roi)):
        raise ValueError("ROI must contain four integer coordinates")
    if type(data.get("invert", False)) is not bool:
        raise ValueError("Invert must be boolean")
    separate_touching = data.get("separate_touching", True)
    if type(separate_touching) is not bool:
        raise ValueError("Automatic separation must be boolean")
    return dict(threshold=threshold, min_area=minimum, blur=blur, roi=roi,
                invert=data.get("invert", False), mode=mode, separate_touching=separate_touching)


class Handler(BaseHTTPRequestHandler):
    server: "DashboardServer"  # pyright: ignore[reportIncompatibleVariableOverride]

    def local_origin(self):
        allowed = f"http://127.0.0.1:{self.server.server_port}"
        return (self.headers.get("Origin") in (None, allowed, f"http://localhost:{self.server.server_port}")
                and self.headers.get("Sec-Fetch-Site") != "cross-site")

    def send(self, content, content_type="application/json", status=200, attachment=None):
        if content_type == "application/json":
            content = json.dumps(content).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        if attachment is not None:
            self.send_header("Content-Disposition", f'attachment; filename="{attachment}"')
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(content)

    def photo(self, identifier):
        if type(identifier) is not int or not 0 <= identifier < len(self.server.photos):
            raise ValueError("Unknown photo")
        path = self.server.photos[identifier]
        image = cv2.imread(str(path))
        if image is None:
            raise ValueError("Photo could not be decoded")
        return path, image

    def do_GET(self):
        parsed = urlparse(self.path)
        try:
            if parsed.path.startswith("/api/sdk/") and not self.local_origin():
                self.send({"error": "Foreign origin rejected"}, status=403)
            elif parsed.path == "/api/sdk/devices":
                self.send(self.server.sdk_camera.devices())
            elif parsed.path == "/api/sdk/frame":
                self.send(self.server.sdk_camera.frame())
            elif parsed.path == "/api/download":
                if not self.local_origin():
                    self.send({"error": "Foreign origin rejected"}, status=403)
                    return
                tokens = parse_qs(parsed.query).get("token", [])
                entry = self.server.downloads.get(tokens[0]) if len(tokens) == 1 else None
                if entry is None:
                    self.send({"error": "Unknown download token"}, status=404)
                    return
                archive, filename = entry
                self.send(archive.read_bytes(), "application/zip", attachment=filename.replace('"', "_"))
            elif parsed.path == "/api/photos":
                settings_path = ROOT / "dokumentasi/photo_settings.json"
                settings = json.loads(settings_path.read_text()) if settings_path.exists() else {}
                photos = []
                warnings = []
                for i, path in enumerate(self.server.photos):
                    image = cv2.imread(str(path))
                    if image is None:
                        warnings.append({"id": i, "name": self.server.photo_names.get(i, path.name), "error": "Photo could not be decoded"})
                        continue
                    photos.append({"id": i, "name": self.server.photo_names.get(i, path.name),
                                   "width": image.shape[1], "height": image.shape[0],
                                   "threshold": initial_photo_threshold(image, settings.get(path.name)),
                                   "min_area": round(image.shape[0] * image.shape[1] * 0.00004)})
                self.send({"folder": str(self.server.folder), "photos": photos, "warnings": warnings})
            elif parsed.path == "/api/image":
                _, image = self.photo(int(parse_qs(parsed.query)["id"][0]))
                # Display copies only. Analysis and ROI coordinates use the original resolution.
                scale = min(1, 1200 / max(image.shape[:2]))
                display = cv2.resize(image, None, fx=scale, fy=scale) if scale < 1 else image
                self.send(cv2.imencode(".jpg", display)[1].tobytes(), "image/jpeg")
            elif parsed.path in ("/", "/app.js", "/style.css"):
                name, mime = {"/": ("index.html", "text/html; charset=utf-8"),
                              "/app.js": ("app.js", "text/javascript"),
                              "/style.css": ("style.css", "text/css")}[parsed.path]
                self.send((ROOT / "web" / name).read_bytes(), mime)
            else:
                self.send({"error": "Not found"}, status=404)
        except CameraError as error:
            self.send({"error": str(error)}, status=503)
        except (ValueError, KeyError, IndexError, cv2.error) as error:
            self.send({"error": str(error)}, status=400)
        except OSError:
            self.send({"error": "Requested file is unavailable"}, status=404)

    def do_POST(self):
        # Local tool, not a public hosting server. Reject foreign browser origins.
        if not self.local_origin():
            self.send({"error": "Foreign origin rejected"}, status=403)
            return
        if self.path not in ("/api/upload", "/api/sdk/start", "/api/sdk/stop",
                             "/api/analyze", "/api/auto", "/api/recommend", "/api/save",
                             "/api/camera/analyze", "/api/camera/auto", "/api/camera/save"):
            self.send({"error": "Not found"}, status=404)
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            camera = self.path in ("/api/camera/analyze", "/api/camera/auto", "/api/camera/save")
            if not 0 < length <= (MAX_BODY if camera or self.path == "/api/upload" else 16384):
                raise ValueError("Invalid request size")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object")
            if self.path == "/api/upload":
                identifier, name, image = import_photo(self.server, data)
                self.send({"photo": {"id": identifier, "name": name,
                           "width": image.shape[1], "height": image.shape[0],
                           "threshold": initial_photo_threshold(image),
                           "min_area": round(image.shape[0] * image.shape[1] * 0.00004)}})
                return
            if self.path == "/api/sdk/start":
                self.send(self.server.sdk_camera.start(data.get("id")))
                return
            if self.path == "/api/sdk/stop":
                self.server.sdk_camera.stop()
                self.send({"stopped": True})
                return
            if camera:
                image = camera_image(data)
            else:
                path, image = self.photo(data.get("id"))
            params = parameters(data)
            calibration = scale_parameters(data)
            if self.path in ("/api/auto", "/api/camera/auto", "/api/recommend"):
                if params["roi"] is not None:
                    x, y, w, h = params["roi"]
                    if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > image.shape[1] or y + h > image.shape[0]:
                        raise ValueError("ROI must lie inside the image")
                if self.path == "/api/recommend":
                    from auto_detection import recommend_detection
                    self.send(recommend_detection(image, min_area=params["min_area"], blur=params["blur"],
                                                  roi=params["roi"], invert=params["invert"],
                                                  separate_touching=params["separate_touching"]))
                else:
                    self.send({"threshold": starting_threshold(image, params["blur"], params["roi"], mode=params["mode"], invert=params["invert"])})
                return
            result = analyze(image, **params)
            apply_scale(result, calibration)
            if self.path in ("/api/save", "/api/camera/save"):
                result["mode"] = params["mode"]
            if self.path == "/api/camera/save":
                destination = self.server.output / "camera" / uuid4().hex
                destination.mkdir(parents=True)
                source = destination / "original.png"
                if not cv2.imwrite(str(source), image):
                    raise OSError("Could not save camera frame")
                save_result(result, source, destination)
                download_url = archive_export(self.server, destination, image, "camera")
                self.send({"output": str(destination), "count": len(result["particles"]), "download_url": download_url})
            elif self.path == "/api/save":
                source = self.server.photos[data["id"]]
                destination = save_photo(result, source, self.server.output)
                download_url = archive_export(self.server, destination, image, self.server.photo_names.get(data["id"], source.name))
                self.send({"output": str(destination), "count": len(result["particles"]), "download_url": download_url})
            elif self.path in ("/api/analyze", "/api/camera/analyze"):
                # Binary is ROI-local; all previews must share full-image coordinates.
                binary = np.zeros(image.shape[:2], dtype=np.uint8)
                x, y, w, h = result["roi"]
                binary[y:y+h, x:x+w] = result["binary"]
                previews = {"result_overlay": result["result_overlay"],
                            "overlay": result["overlay"], "mask_numbered": result["mask_numbered"],
                            "binary": binary, "review_overlay": result.get("review_overlay", result["overlay"])}
                images = {}
                for key, display in previews.items():
                    scale = min(1, 1400 / max(display.shape[:2]))
                    if scale < 1:
                        display = cv2.resize(display, None, fx=scale, fy=scale)
                    images[key] = "data:image/png;base64," + base64.b64encode(cv2.imencode(".png", display)[1]).decode()
                areas = [p["area_px2"] for p in result["particles"]]
                counts, edges = np.histogram(areas, bins=min(10, len(areas))) if areas else ([], [])
                self.send({**({"calibration": calibration} if calibration is not None else {}),
                           "particles": result["particles"], "border_excluded": result["border_excluded"],
                           "background_excluded": result["background_excluded"],
                           "mode": result.get("mode", params["mode"]),
                           "review_regions": result.get("review_regions", []),
                           "review_count": result.get("review_count", 0),
                           "foreground_diagnostics": result.get("foreground_diagnostics", {}),
                           "separate_touching": params["separate_touching"],
                           "separated_count": result.get("separated_count", 0),
                           "remaining_uncertain_groups": result.get("remaining_uncertain_groups", result.get("uncertain_count", 0)),
                           "separation_algorithm_version": result.get("separation_algorithm_version"),
                           "width": image.shape[1], "height": image.shape[0], "roi": result["roi"],
                           "images": images, "histogram": {"counts": list(map(int, counts)), "edges": list(map(float, edges))}})
            else:
                self.send({"error": "Not found"}, status=404)
        except CameraError as error:
            self.send({"error": str(error)}, status=503)
        except (ValueError, TypeError, KeyError, OverflowError, cv2.error) as error:
            self.send({"error": str(error)}, status=400)
        except OSError as error:
            self.send({"error": str(error)}, status=500)


class DashboardServer(HTTPServer):
    sdk_camera: ToupCamera
    folder: Path
    photos: list[Path]
    output: Path
    photo_names: dict[int, str]
    downloads: dict[str, tuple[Path, str]]

    def server_close(self):
        try:
            if hasattr(self, "sdk_camera"):
                self.sdk_camera.stop()
        finally:
            super().server_close()


def create_server(folder, output, port=8765, sdk_camera=None):
    folder = Path(folder).resolve()
    output = Path(output).resolve()
    photos = sorted(p for p in folder.glob('*') if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff") and p.is_file())
    imports = sorted(p for p in (output / '_imports').glob('*.png') if p.is_file() and not p.is_symlink())
    photos.extend(p for p in imports if p not in photos)
    server = DashboardServer(("127.0.0.1", port), Handler)
    server.sdk_camera = sdk_camera if sdk_camera is not None else ToupCamera()
    server.folder = folder
    server.photos = photos
    server.output = output
    server.photo_names = {i: p.name for i, p in enumerate(server.photos)}
    for identifier, path in enumerate(server.photos):
        if path not in imports:
            continue
        try:
            metadata = path.with_suffix('.json')
            if not metadata.is_symlink() and metadata.stat().st_size <= 2048:
                name = json.loads(metadata.read_text(encoding='utf-8')).get('name')
                if isinstance(name, str) and name.strip():
                    server.photo_names[identifier] = name[:120]
        except (OSError, ValueError, AttributeError):
            pass
    server.downloads = {}
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--photos", type=Path, default=ROOT.parent / "foto")
    parser.add_argument("--output", type=Path, default=ROOT / "outputs/web_dashboard")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    server = create_server(args.photos, args.output, args.port)
    address = f"http://127.0.0.1:{server.server_port}"
    print(f"Rice dashboard: {address} | {len(server.photos)} photos | Ctrl+C to stop", flush=True)
    if not args.no_browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()