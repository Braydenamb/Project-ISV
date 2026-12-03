"""Real-server robust-mode browser smoke; no camera hardware or mocked analysis.

Run from Project: PYTHONPATH=. .venv/bin/python tests/robust_browser_smoke.py
"""
import json
from pathlib import Path
import tempfile
import threading

import cv2
import numpy as np
from playwright.sync_api import sync_playwright

from web_app import create_server


def main():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        # Uneven illumination, two isolated grains and an ambiguous touching region.
        image = np.repeat(np.linspace(15, 90, 360, dtype=np.uint8)[None, :, None], 240, axis=0)
        image = np.repeat(image, 3, axis=2)
        for center in ((65, 65), (170, 65), (120, 165), (145, 165)):
            cv2.ellipse(image, center, (23, 9), 15, 0, 360, (225, 225, 225), -1)
        # Hollow texture is rejected, separately from the uncertain touching grains.
        cv2.circle(image, (285, 165), 30, (225, 225, 225), 2)
        for name in ("first.png", "second.png"):
            assert cv2.imwrite(str(root / name), image)
        server = create_server(root, root / "exports", 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path="/usr/bin/chromium", headless=True,
                                                     args=["--no-sandbox"])
                page = browser.new_page(viewport={"width": 1400, "height": 1100})
                page.set_default_timeout(10000)
                errors, requests, urls = [], [], []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("request", lambda request: urls.append(request.url))
                page.on("request", lambda request: requests.append((request.url, request.post_data_json))
                        if request.method == "POST" else None)
                page.add_init_script("""window.cameraRequests=0;window.discoveryRequests=0;
                    navigator.mediaDevices.enumerateDevices=async()=>{window.discoveryRequests++;return [];};
                    navigator.mediaDevices.getUserMedia=async()=>{window.cameraRequests++;throw Error('Unexpected capture');};""")
                page.goto(f"http://127.0.0.1:{server.server_port}")
                page.wait_for_function("current()?.result && !photoBusy && !current().autoPending && !current().bestPending")
                assert requests[0][0].endswith('/api/recommend')
                assert not any(url.endswith('/api/auto') for url, body in requests)
                assert next(body for url, body in requests if url.endswith('/api/analyze'))['threshold'] == page.evaluate('current().params.threshold')
                assert page.locator("#detectionMode").count() == 1, "Detection-mode selector is missing"
                assert page.locator("#detectionMode").input_value() in ("classic", "robust")
                assert "Auto selected" in page.locator("#autoBestStatus").inner_text()
                page.locator("#detectionMode").select_option("robust")
                page.wait_for_function("!photoBusy && !current().pending")
                assert page.evaluate("window.discoveryRequests") == 0
                assert not page.locator("#cameraControls").is_visible()
                assert not page.locator("#cameraStart").is_visible()
                assert "uneven lighting" in page.locator("#detectionHelp").inner_text()
                assert "touching" in page.locator("#detectionHelp").inner_text()
                assert 0 <= int(page.locator("#thresholdNumber").input_value()) <= 255
                page.locator("#thresholdNumber").fill("83")
                page.locator("#thresholdNumber").press("Tab")
                page.wait_for_function("!photoBusy && !current().pending")
                classic_threshold = page.evaluate("current().thresholds.classic")
                page.locator("#detectionMode").select_option("classic")
                page.wait_for_function("!photoBusy && !current().pending")
                assert int(page.locator("#thresholdNumber").input_value()) == classic_threshold
                page.locator("#thresholdNumber").fill("30")
                page.locator("#thresholdNumber").press("Tab")
                page.wait_for_function("!photoBusy && !current().pending")
                with page.expect_response("**/api/analyze") as analyzed:
                    page.locator("#detectionMode").select_option("robust")
                response = analyzed.value
                assert response.ok, response.text()
                result = response.json()
                analysis_body = response.request.post_data_json
                assert analysis_body is not None and analysis_body["mode"] == "robust"
                assert page.locator("#thresholdNumber").input_value() == "83"
                assert "review_count" in result, "Real API must return review-region count"
                page.wait_for_function("!photoBusy && current().pending===false")
                assert page.locator("#reviewCount").inner_text() == str(result["review_count"])
                regions = result["review_regions"]
                rejected = sum(r["reason"].startswith("rejected") for r in regions)
                assert rejected > 0 and len(regions) > rejected, "Fixture must exercise red and yellow separately"
                assert page.locator("#uncertainCount").inner_text() == str(len(regions)-rejected)
                assert page.locator("#rejectedCount").inner_text() == str(rejected)
                assert not page.locator("#reviewDetails").evaluate("el=>el.open")
                page.locator("#reviewDetails > summary").click()
                assert page.locator("#reviewRegions tr").count() == len(regions)
                for index, region in enumerate(regions):
                    row = page.locator("#reviewRegions tr").nth(index).inner_text()
                    assert region["reason"].replace("_", " ") in row
                    assert f'{region["x"]}, {region["y"]}, {region["width"]}, {region["height"]}' in row
                page.locator("#reviewDetails > summary").click()
                assert "not verified grains" in page.locator("#reviewWarning").inner_text()
                assert "yellow" in page.locator("#overlayLegend").inner_text().lower()
                assert "red" in page.locator("#overlayLegend").inner_text().lower()
                assert page.locator("#count").inner_text() == str(len(result["particles"]))
                assert page.locator("#saveState").inner_text() == "Not saved / changed"
                with page.expect_response("**/api/save") as saved:
                    page.locator("#save").click()
                assert saved.value.ok, saved.value.text()
                save_body = saved.value.request.post_data_json
                assert save_body is not None and save_body["mode"] == "robust"
                metadata = json.loads((Path(saved.value.json()["output"]) / "summary.json").read_text())
                assert metadata["mode"] == "robust"
                assert metadata["review_count"] == result["review_count"]
                page.wait_for_function("document.querySelector('#saveState').textContent==='Saved'")
                page.locator("#next").click()
                page.wait_for_function("active===1 && !photoBusy && !current().autoPending && !current().bestPending")
                assert page.locator("#detectionMode").input_value() in ("classic", "robust")
                page.locator("#previous").click()
                page.wait_for_function("active===0 && !photoBusy")
                assert page.locator("#detectionMode").input_value() == "robust"
                assert sum(url.endswith("/api/recommend") for url, _ in requests) == 2, "Auto runs once per new photo, not on restore"
                # Backward-compatible rendering of a classic response without review_count.
                page.evaluate("() => {const data={...current().result};delete data.review_count;render(data);}")
                assert page.locator("#reviewCount").inner_text() == "0"
                # Delay a real Auto response: typing alone must invalidate it, before blur.
                page.locator("#advanced > summary").click()
                page.evaluate("""()=>{
                    const original=window.fetch;window.autoHeld=false;
                    window.fetch=async(path,options)=>{
                        const response=await original(path,options);
                        if(path==='/api/auto'){window.autoHeld=true;await new Promise(r=>window.releaseAuto=r);}
                        return response;
                    };window.restoreAuto=()=>{window.fetch=original;};
                }""")
                page.locator("#auto").click()
                page.wait_for_function("window.autoHeld")
                page.locator("#thresholdNumber").fill("81")
                page.evaluate("window.releaseAuto();window.restoreAuto()")
                page.wait_for_function("!current().autoPending && !current().bestPending && !photoBusy")
                assert page.locator("#thresholdNumber").input_value() == "81"
                assert page.evaluate("current().params.threshold") == 81
                page.locator("#advanced > summary").click()
                assert page.evaluate("window.discoveryRequests") == 0
                assert page.evaluate("window.cameraRequests") == 0
                assert not any("/api/sdk/" in url or "/api/camera/" in url for url in urls)
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
                # First-selection Auto is also guarded against a user's edits.
                race = browser.new_page()
                race.add_init_script("""const original=window.fetch;window.initialHeld=false;
                    window.fetch=async(path,options)=>{
                        const response=await original(path,options);
                        if(path==='/api/recommend'){window.initialHeld=true;await new Promise(r=>window.releaseInitial=r);}
                        return response;
                    };""")
                race.goto(f"http://127.0.0.1:{server.server_port}")
                race.wait_for_function("window.initialHeld && current()?.bestPending && !photoBusy")
                race.locator("#thresholdNumber").fill("91")
                race.evaluate("window.releaseInitial()")
                race.wait_for_function("!current().autoPending && !current().bestPending && !photoBusy")
                assert race.evaluate("current().params.threshold") == 91
                race.close()
                server.photos = []
                page.reload()
                page.wait_for_function("document.querySelector('#status').textContent.startsWith('No photos found')")
                assert page.locator("#detectionMode").input_value() == "robust"
                assert "Start live camera" not in page.locator("#status").inner_text()
                assert page.locator("#filename").inner_text() == "No photo selected"
                assert page.evaluate("window.discoveryRequests") == 0
                assert not errors, errors
                browser.close()
                print("Robust browser PASS: photo-only automatic mode selection, once-per-photo recommendation, Standard/Robust threshold retention, initial and explicit Auto/manual races, review reasons/boxes, real exports, no discovery/capture, empty library, mobile width")
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    main()
