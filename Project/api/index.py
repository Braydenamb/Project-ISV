"""Vercel API for the isolated, per-browser grain analysis workspace."""
import base64
import binascii
import hashlib
import io
import json
import math
import os
import re
import secrets
import zipfile
from pathlib import Path
from urllib.parse import parse_qs
from uuid import UUID, uuid4

import cv2
import numpy as np
import psycopg
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from contextlib import asynccontextmanager

from auto_detection import recommend_detection
from particle_counter import analyze, save_result, save_photo, starting_threshold
from web_app import initial_photo_threshold, parameters
from web_io import EXPORT_FILES, EXPORT_README, apply_scale, decode_raster, safe_name, scale_parameters

ROOT = Path(__file__).resolve().parents[1]
MAX_REQUEST = 4 * 1024 * 1024
MAX_RESPONSE = 4 * 1024 * 1024
MAX_PREVIEW = 700
MAX_REVIEWS = 200
TOKEN_COOKIE = "grain_cap"


def database():
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("Database is not configured")
    return psycopg.connect(url, connect_timeout=5)


def init_db():
    with database() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS grain_photos (
          id uuid PRIMARY KEY, owner_hash text NOT NULL, name text NOT NULL,
          image bytea NOT NULL, created_at timestamptz NOT NULL DEFAULT now())""")
        conn.execute("CREATE INDEX IF NOT EXISTS grain_photos_owner ON grain_photos(owner_hash)")
        conn.execute("""CREATE TABLE IF NOT EXISTS grain_exports (
          id uuid PRIMARY KEY, owner_hash text NOT NULL, bytes bytea NOT NULL,
          created_at timestamptz NOT NULL DEFAULT now())""")
        conn.execute("CREATE INDEX IF NOT EXISTS grain_exports_owner ON grain_exports(owner_hash)")


@asynccontextmanager
async def lifespan(app):
    if os.environ.get("DATABASE_URL"):
        init_db()
    yield


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


def owner(request):
    token = request.cookies.get(TOKEN_COOKIE, "")
    if len(token) < 40 or len(token) > 128 or not re.fullmatch(r"[A-Za-z0-9_-]+", token):
        return None
    try:
        if len(base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))) < 32:
            return None
    except (ValueError, binascii.Error):
        return None
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def same_origin(request):
    origin = request.headers.get("origin")
    host = request.headers.get("host")
    return bool(host and (origin is None or origin == f"https://{host}")
                and request.headers.get("sec-fetch-site", "same-origin") not in ("cross-site", "same-site"))


def require_owner(request, write=False):
    if write and not same_origin(request):
        return None, JSONResponse({"error": "Foreign origin rejected"}, status_code=403)
    key = owner(request)
    if not key:
        return None, JSONResponse({"error": "Session required"}, status_code=401)
    return key, None


def json_response(data, status=200):
    body = json.dumps(data, separators=(",", ":"), allow_nan=False).encode()
    if len(body) > MAX_RESPONSE:
        return JSONResponse({"error": "Response exceeds the 4 MiB limit"}, status_code=413)
    return Response(body, status_code=status, media_type="application/json", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


async def body_object(request, limit=MAX_REQUEST):
    raw = await request.body()
    if not raw or len(raw) > limit:
        raise ValueError("Invalid request size (maximum 4 MiB)")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return data


def photo_info(identifier, key):
    if isinstance(identifier, str) and identifier.startswith("sample-"):
        names = sorted((ROOT / "samples").glob("*.jpeg"))
        try:
            index = int(identifier.removeprefix("sample-"))
            if not 0 <= index < len(names): raise ValueError()
            path = names[index]
        except ValueError:
            raise ValueError("Unknown photo") from None
        raw = path.read_bytes()
        image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
        if image is None: raise ValueError("Photo could not be decoded")
        return identifier, path.name, raw, image
    try:
        photo_id = UUID(str(identifier))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Unknown photo") from None
    with database() as conn:
        row = conn.execute("SELECT name,image FROM grain_photos WHERE id=%s AND owner_hash IN (%s,%s)", (photo_id, key, "public")).fetchone()
    if not row:
        raise LookupError("Unknown photo")
    raw = bytes(row[1])
    image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
    if image is None:
        raise ValueError("Photo could not be decoded")
    return photo_id, row[0], raw, image


def image_bytes(extension, image):
    ok, encoded = cv2.imencode(extension, image)
    if not ok:
        raise OSError("Image could not be encoded")
    return encoded.tobytes()


@app.post("/api/session")
def create_session(request: Request):
    if not same_origin(request):
        return JSONResponse({"error": "Foreign origin rejected"}, status_code=403)
    if owner(request):
        return json_response({"ok": True})
    token = secrets.token_urlsafe(32)
    response = json_response({"ok": True})
    response.set_cookie(TOKEN_COOKIE, token, max_age=31536000, httponly=True, secure=True, samesite="strict", path="/")
    return response


@app.get("/api/photos")
def photos(request: Request):
    key, error = require_owner(request)
    if error: return error
    try:
        result = []
        for i, path in enumerate(sorted((ROOT / "samples").glob("*.jpeg"))):
            image = cv2.imread(str(path))
            if image is not None:
                result.append({"id": f"sample-{i}", "name": path.name, "width": int(image.shape[1]), "height": int(image.shape[0]),
                               "threshold": initial_photo_threshold(image), "min_area": round(image.shape[0]*image.shape[1]*.00004)})
        if not os.environ.get("DATABASE_URL"):
            return json_response({"folder": "Public samples", "photos": result, "warnings": []})
        with database() as conn:
            rows = conn.execute("SELECT id,name,image FROM grain_photos WHERE owner_hash IN (%s,%s) ORDER BY created_at,id", (key, "public")).fetchall()
        for identifier, name, raw in rows:
            image = cv2.imdecode(np.frombuffer(bytes(raw), np.uint8), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
            if image is not None:
                result.append({"id": str(identifier), "name": name, "width": int(image.shape[1]), "height": int(image.shape[0]),
                               "threshold": initial_photo_threshold(image), "min_area": round(image.shape[0] * image.shape[1] * .00004)})
        return json_response({"folder": "Your private library", "photos": result, "warnings": []})
    except Exception:
        return JSONResponse({"error": "Photo library is temporarily unavailable"}, status_code=503)


@app.get("/api/image")
def photo_image(request: Request, id: str):
    key, error = require_owner(request)
    if error: return error
    try:
        _, _, raw, image = photo_info(id, key)
        scale = min(1, 1200 / max(image.shape[:2]))
        display = cv2.resize(image, None, fx=scale, fy=scale) if scale < 1 else image
        return Response(image_bytes(".jpg", display), media_type="image/jpeg", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
    except LookupError as exc: return JSONResponse({"error": str(exc)}, status_code=404)
    except Exception: return JSONResponse({"error": "Image is temporarily unavailable"}, status_code=503)


@app.post("/api/upload")
async def upload(request: Request):
    key, error = require_owner(request, True)
    if error: return error
    try:
        data = await body_object(request)
        name = safe_name(data.get("name"))
        image, _, _ = decode_raster(data.get("data_url"))
        raw = image_bytes(".png", image)
        identifier = uuid4()
        with database() as conn:
            conn.execute("INSERT INTO grain_photos(id,owner_hash,name,image) VALUES(%s,%s,%s,%s)", (identifier, key, name, raw))
        return json_response({"photo": {"id": str(identifier), "name": name, "width": image.shape[1], "height": image.shape[0],
                                         "threshold": initial_photo_threshold(image), "min_area": round(image.shape[0]*image.shape[1]*.00004)}})
    except (ValueError, TypeError, json.JSONDecodeError) as exc: return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception: return JSONResponse({"error": "Upload could not be stored"}, status_code=503)


@app.post("/api/{action}")
async def analyze_api(action: str, request: Request):
    if action not in ("analyze", "auto", "recommend", "save"):
        return JSONResponse({"error": "Not found"}, status_code=404)
    key, error = require_owner(request, True)
    if error: return error
    try:
        data = await body_object(request)
        _, name, _, image = photo_info(data.get("id"), key)
        params = parameters(data)
        calibration = scale_parameters(data)
        roi = params["roi"]
        if roi is not None:
            x, y, w, h = roi
            if x < 0 or y < 0 or w <= 0 or h <= 0 or x+w > image.shape[1] or y+h > image.shape[0]:
                raise ValueError("ROI must lie inside the image")
        if action in ("auto", "recommend"):
            if action == "recommend":
                return json_response(recommend_detection(image, min_area=params["min_area"], blur=params["blur"], roi=roi,
                                                         invert=params["invert"], separate_touching=params["separate_touching"]))
            return json_response({"threshold": starting_threshold(image, params["blur"], roi, mode=params["mode"], invert=params["invert"])})
        result = analyze(image, **params)
        apply_scale(result, calibration)
        if action == "save":
            result["mode"] = params["mode"]
            with __import__("tempfile").TemporaryDirectory() as tmp:
                dest = Path(tmp)
                source = dest / "original.png"
                if not cv2.imwrite(str(source), image): raise OSError("Could not save original image")
                save_result(result, source, dest)
                (dest / "README.txt").write_text(EXPORT_README, encoding="utf-8")
                stream = io.BytesIO()
                with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                    for filename in EXPORT_FILES: archive.write(dest / filename, arcname=filename)
            archive_bytes = stream.getvalue()
            if not os.environ.get("DATABASE_URL"):
                return Response(archive_bytes, media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="grain-analysis.zip"', "Cache-Control": "no-store"})
            if len(archive_bytes) > MAX_RESPONSE: return JSONResponse({"error": "Export exceeds the 4 MiB limit"}, status_code=413)
            export_id = uuid4()
            with database() as conn:
                conn.execute("INSERT INTO grain_exports(id,owner_hash,bytes) VALUES(%s,%s,%s)", (export_id, key, archive_bytes))
            return json_response({"output": "Saved in your private library", "count": len(result["particles"]), "download_url": f"/api/download?token={export_id}"})
        binary = np.zeros(image.shape[:2], dtype=np.uint8)
        x, y, w, h = result["roi"]
        binary[y:y+h, x:x+w] = result["binary"]
        previews = {"result_overlay": result["result_overlay"], "overlay": result["overlay"], "mask_numbered": result["mask_numbered"],
                    "binary": binary, "review_overlay": result.get("review_overlay", result["overlay"])}
        previews_out = {}
        for key_name, display in previews.items():
            scale = min(1, MAX_PREVIEW / max(display.shape[:2]))
            if scale < 1: display = cv2.resize(display, None, fx=scale, fy=scale)
            previews_out[key_name] = "data:image/jpeg;base64," + base64.b64encode(image_bytes(".jpg", display)).decode("ascii")
        areas = [p["area_px2"] for p in result["particles"]]
        counts, edges = np.histogram(areas, bins=min(10, len(areas))) if areas else ([], [])
        regions = result.get("review_regions", [])
        response_data = {**({"calibration": calibration} if calibration is not None else {}), "particles": result["particles"],
                         "border_excluded": result["border_excluded"], "background_excluded": result["background_excluded"],
                         "mode": result.get("mode", params["mode"]), "review_regions": regions[:MAX_REVIEWS],
                         "review_count": result.get("review_count", 0), "review_regions_truncated": len(regions) > MAX_REVIEWS,
                         "foreground_diagnostics": result.get("foreground_diagnostics", {}), "separate_touching": params["separate_touching"],
                         "separated_count": result.get("separated_count", 0), "remaining_uncertain_groups": result.get("remaining_uncertain_groups", result.get("uncertain_count", 0)),
                         "separation_algorithm_version": result.get("separation_algorithm_version"), "width": image.shape[1], "height": image.shape[0],
                         "roi": result["roi"], "images": previews_out,
                         "histogram": {"counts": list(map(int, counts)), "edges": list(map(float, edges))}}
        return json_response(response_data)
    except (ValueError, TypeError, KeyError, OverflowError, json.JSONDecodeError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except LookupError as exc: return JSONResponse({"error": str(exc)}, status_code=404)
    except Exception: return JSONResponse({"error": "Analysis service is temporarily unavailable"}, status_code=503)


@app.get("/api/download")
def download(request: Request, token: str):
    key, error = require_owner(request)
    if error: return error
    try:
        export_id = UUID(token)
        with database() as conn:
            row = conn.execute("SELECT bytes FROM grain_exports WHERE id=%s AND owner_hash=%s", (export_id, key)).fetchone()
        if not row: return JSONResponse({"error": "Unknown download token"}, status_code=404)
        return Response(bytes(row[0]), media_type="application/zip", headers={"Cache-Control": "no-store", "Content-Disposition": 'attachment; filename="grain-analysis.zip"', "X-Content-Type-Options": "nosniff"})
    except ValueError: return JSONResponse({"error": "Unknown download token"}, status_code=404)
    except Exception: return JSONResponse({"error": "Export is temporarily unavailable"}, status_code=503)


@app.get("/api/404")
def not_found():
    return JSONResponse({"error": "Not found"}, status_code=404)


@app.get("/")
def index():
    return Response((ROOT / "web/index.html").read_bytes(), media_type="text/html; charset=utf-8")


@app.get("/{asset}")
def asset(asset: str):
    if asset not in ("app.js", "style.css"):
        return JSONResponse({"error": "Not found"}, status_code=404)
    mime = "text/javascript" if asset == "app.js" else "text/css"
    return Response((ROOT / "web" / asset).read_bytes(), media_type=mime)
