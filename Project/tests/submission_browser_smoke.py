"""Real-server submission journey, including empty-library recovery and ZIP download.
Run: PYTHONPATH=. .venv/bin/python tests/submission_browser_smoke.py
"""
import json
from pathlib import Path
import tempfile
import threading
import zipfile

import cv2
import numpy as np
from playwright.sync_api import sync_playwright
from web_app import create_server


def ready(page):
    page.wait_for_function("current()?.result && !photoBusy && !current().pending && !current().bestPending && !importBusy && canvas.dataset.ready==='true'", timeout=30000)


def main():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        images = root / "photos"
        images.mkdir()
        server = create_server(images, root / "exports", 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path="/usr/bin/chromium", headless=True, args=["--no-sandbox"])
                page = browser.new_page(viewport={"width":1280,"height":1000}, accept_downloads=True)
                page.set_default_timeout(5000)
                errors, requests = [], []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("request", lambda request: requests.append(request.url))
                page.goto(f"http://127.0.0.1:{server.server_port}")
                page.wait_for_function("active===-1")
                image = np.zeros((160,240,3), dtype=np.uint8)
                cv2.ellipse(image,(100,80),(25,10),0,0,360,(220,220,220),-1)
                _, encoded = cv2.imencode(".png", image)
                name = '<img src=x onerror=alert(1)>.png'
                with page.expect_file_chooser() as chooser:
                    page.locator("#importPhotos").click()
                chooser.value.set_files([
                    {"name":name,"mimeType":"image/png","buffer":encoded.tobytes()},
                    {"name":"broken.png","mimeType":"image/png","buffer":b"not an image"},
                ])
                ready(page)
                assert page.locator(".photo").count() == 1
                assert "broken.png" in page.locator("#uploadStatus").inner_text()
                assert "1" in page.locator("#uploadStatus").inner_text()
                assert page.locator(".photo .name").inner_text()
                assert page.locator("#photos .name img").count() == 0
                assert not page.locator("#next").is_disabled()
                page.locator("#helpOpen").click()
                assert page.locator("#helpDialog").evaluate("el=>el.open")
                page.keyboard.press("Escape")
                assert not page.locator("#helpDialog").evaluate("el=>el.open")
                page.locator("#viewer").focus()
                initial = int(page.locator("#thresholdNumber").input_value())
                page.keyboard.press("-")
                ready(page)
                assert int(page.locator("#thresholdNumber").input_value()) == max(0, initial-5)
                box = page.locator("#viewer").bounding_box()
                assert box is not None
                page.mouse.move(box["x"]+box["width"]*.1,box["y"]+box["height"]*.1)
                page.mouse.down()
                page.mouse.move(box["x"]+box["width"]*.9,box["y"]+box["height"]*.9,steps=5)
                page.mouse.up()
                ready(page)
                assert page.evaluate("current().params.roi !== null")
                page.locator("#calibration > summary").click()
                page.locator("#scaleMmPerPx").fill("-1")
                page.locator("#applyScale").click()
                assert "positive" in page.locator("#calibrationStatus").inner_text()
                assert "scale_mm_per_px" not in page.evaluate("current().params")
                page.locator("#scaleMmPerPx").fill("0.1")
                page.locator("#scaleReference").fill("User ruler, 10 pixels per mm")
                page.locator("#applyScale").click()
                ready(page)
                assert page.evaluate("current().params.scale_mm_per_px") == .1
                assert "unverified" in page.locator("#calibrationStatus").inner_text().lower()
                assert "mm²" in (page.locator("#measurementUnit").text_content() or ""), page.evaluate("current().result.calibration")
                page.locator("#save").click()
                page.wait_for_function("current().saved && !document.querySelector('#downloadExport').hidden")
                with page.expect_download() as download_info:
                    page.locator("#downloadExport").click()
                archive = zipfile.ZipFile(download_info.value.path())
                assert any(name.endswith(".csv") for name in archive.namelist())
                assert any(name.endswith(".json") for name in archive.namelist())
                reports = [json.loads(archive.read(name)) for name in archive.namelist() if name.endswith('.json')]
                assert any(report.get("calibrated") is False for report in reports)
                assert any(report.get("calibration", {}).get("status") == "user_supplied_unverified" for report in reports)
                assert any(b"area_mm2" in archive.read(name) for name in archive.namelist() if name.endswith(".csv"))
                page.locator("#clearScale").click()
                assert page.locator("#downloadExport").is_hidden()
                ready(page)
                assert "scale_mm_per_px" not in page.evaluate("current().params")
                # Existing settings survive appending another photo.
                page.evaluate("window.previousParams=JSON.stringify(current().params)")
                _, jpeg = cv2.imencode(".jpg", image)
                page.locator("#photoUpload").set_input_files({"name":"second.jpg","mimeType":"image/jpeg","buffer":jpeg.tobytes()})
                ready(page)
                assert page.locator(".photo").count() == 2
                page.locator("#previous").click()
                ready(page)
                assert page.evaluate("JSON.stringify(current().params)===window.previousParams")
                # No stale results can be saved after a failed reanalysis.
                page.route("**/api/analyze", lambda route: route.fulfill(status=500, content_type="application/json", body='{"error":"test unavailable"}'))
                page.locator("#viewer").focus()
                page.keyboard.press("-")
                page.wait_for_function("document.querySelector('#status').className==='error'")
                assert page.locator("#save").is_disabled()
                assert page.locator("#downloadExport").is_hidden()
                page.set_viewport_size({"width":390,"height":844})
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                assert not any(url.endswith('/null') for url in requests), requests
                assert not errors, errors
                browser.close()
                print("Submission browser PASS: import/invalid image, empty recovery, auto, keyboard ROI, user scale, downloadable ZIP, invalidation, session settings, help, mobile")
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    main()
