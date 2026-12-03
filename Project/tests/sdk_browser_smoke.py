"""Hardware-free SDK transport smoke test against the real analysis server."""
import base64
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
        image = np.zeros((120, 160, 3), np.uint8)
        cv2.rectangle(image, (20, 20), (40, 40), (255, 255, 255), -1)
        cv2.imwrite(str(root / "photo.png"), image)
        encoded = cv2.imencode(".jpg", image)[1]
        frame = "data:image/jpeg;base64," + base64.b64encode(encoded).decode()
        server = create_server(root, root / "exports", 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path="/usr/bin/chromium", headless=True,
                                                     args=["--no-sandbox"])
                page = browser.new_page(viewport={"width": 1400, "height": 1100})
                page.set_default_timeout(5000)
                errors, requests = [], []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.add_init_script("""window.webcamRequests=0;
                    navigator.mediaDevices.enumerateDevices=async()=>[
                        {kind:'videoinput',deviceId:'builtin',label:'HP webcam'}];
                    navigator.mediaDevices.getUserMedia=async()=>{window.webcamRequests++;throw Error('No webcam fallback');};""")
                identifier = "sdk:opaque/007?exact=Yes"
                mode = {"error": None, "empty": False}

                def sdk(route):
                    endpoint = route.request.url.rsplit("/", 1)[-1]
                    body = route.request.post_data_json if route.request.method == "POST" else None
                    requests.append((endpoint, body))
                    if mode["error"] and (not mode.get("error_path") or mode["error_path"] == endpoint):
                        route.fulfill(status=503, json={"error": mode["error"]})
                    elif endpoint == "devices":
                        route.fulfill(json={"version": "fixture-sdk", "devices": [] if mode["empty"] else [
                            {"id": identifier, "name": "ToupCam fixture"}]})
                    elif endpoint == "start":
                        route.fulfill(json={"width": 160, "height": 120})
                    elif endpoint == "frame":
                        route.fulfill(json={"frame": frame})
                    else:
                        route.fulfill(json={"stopped": True})

                page.route("**/api/sdk/*", sdk)
                page.goto(f"http://127.0.0.1:{server.server_port}/?camera=1")
                page.wait_for_function("current()?.result && !photoBusy && !current().autoPending && !current().bestPending")
                page.locator("#detectionMode").select_option("classic")
                page.wait_for_function("!photoBusy && !current().pending")
                assert page.locator("#cameraMethod").input_value() == "browser"
                assert not requests, "SDK discovery must be explicit; never auto-open"
                page.locator("#cameraMethod").select_option("sdk")
                page.wait_for_function("document.querySelector('#cameraDevice').options.length===2")
                page.locator("#cameraDevice").select_option(identifier)
                page.locator("#cameraStart").click()
                page.wait_for_function("document.querySelector('#status').textContent.startsWith('Live detection')")
                assert ("start", {"id": identifier}) in requests
                assert page.locator("#count").inner_text() == "1"
                for control in ("cameraMethod", "cameraDevice", "cameraRefresh"):
                    assert page.locator("#" + control).is_disabled()
                # Input starts fetching immediately and busy changes coalesce to latest settings.
                page.wait_for_function("!cameraBusy")
                page.evaluate("""()=>{
                    window.frameCalls=0;window.releaseFrame=null;const original=window.fetch;
                    window.fetch=async(path,options)=>{
                        if(path==='/api/sdk/frame'){
                            window.frameCalls++;
                            if(window.frameCalls===1)await new Promise(r=>window.releaseFrame=r);
                        }
                        return original(path,options);
                    };window.restoreFrame=()=>{window.fetch=original;};
                    document.querySelector('#thresholdNumber').value='250';
                    document.querySelector('#thresholdNumber').dispatchEvent(new Event('change'));
                }""")
                assert page.evaluate("window.frameCalls") == 1
                page.locator("#thresholdNumber").fill("255")
                page.locator("#thresholdNumber").press("Tab")
                assert page.evaluate("window.frameCalls") == 1
                assert page.locator("#save").is_disabled()
                page.evaluate("window.releaseFrame();window.restoreFrame()")
                page.wait_for_function("current().pending===false && current().result.params.threshold===255")
                page.locator("#thresholdNumber").fill("255")
                page.locator("#thresholdNumber").press("Tab")
                page.wait_for_function("document.querySelector('#count').textContent==='0'")
                page.locator("#thresholdNumber").fill("127")
                page.locator("#thresholdNumber").press("Tab")
                page.wait_for_function("document.querySelector('#count').textContent==='1'")
                with page.expect_response("**/api/camera/save") as saved:
                    page.locator("#save").click()
                assert saved.value.ok
                assert Path(saved.value.json()["output"]).is_dir()
                originals = list((root / "exports/camera").glob("*/original.png"))
                assert len(originals) == 1
                np.testing.assert_array_equal(cv2.imread(str(originals[0])), cv2.imdecode(encoded, cv2.IMREAD_COLOR))
                page.locator("#cameraStop").click()
                page.wait_for_function("!cameraStarting && !sdkActive")
                page.wait_for_timeout(100)
                assert ("stop", {}) in requests
                # Missing SDK/USB must be actionable, recoverable and never open a webcam.
                mode["error"] = "SDK library missing"
                page.locator("#cameraRefresh").click()
                page.wait_for_function("document.querySelector('#cameraDevicesInfo').textContent.includes('SDK library missing')")
                page.locator("#cameraStart").click()
                page.wait_for_function("document.querySelector('#status').textContent.startsWith('Cannot start camera')")
                assert page.locator("#cameraMethod").is_enabled()
                mode["error"], mode["empty"] = None, True
                page.locator("#cameraRefresh").click()
                page.wait_for_function("document.querySelector('#cameraDevicesInfo').textContent.includes('No ToupCam SDK USB')")
                mode["empty"] = False
                page.locator("#cameraRefresh").click()
                page.wait_for_function("document.querySelector('#cameraDevice').options.length===2")
                page.locator("#cameraDevice").select_option(identifier)

                def hold_response(endpoint):
                    page.evaluate("""endpoint=>{
                        window.held=false;window.release=null;const original=window.fetch;
                        window.fetch=async(path,options)=>{
                            const response=await original(path,options);
                            if(path===endpoint&&!window.held){window.held=true;await new Promise(r=>window.release=r);}
                            return response;
                        };
                        window.restore=()=>{window.fetch=original;};
                    }""", endpoint)

                def wait_live():
                    page.wait_for_function("sdkActive && !cameraStarting && document.querySelector('#status').textContent.startsWith('Live detection')")

                mode["error"] = "USB camera disconnected"
                page.locator("#cameraStart").click()
                page.wait_for_function("document.querySelector('#status').textContent.includes('USB camera disconnected')")
                assert page.locator("#cameraStart").is_enabled()
                mode["error"] = None

                # Cancellation of a late successful start must stop before a new start.
                hold_response("/api/sdk/start")
                page.locator("#cameraStart").click()
                page.wait_for_function("window.held")
                assert page.locator("#cameraMethod").is_disabled()
                checkpoint = len(requests)
                page.locator("#cameraStop").click()
                page.locator("#cameraStart").click()
                page.evaluate("window.release();window.restore()")
                wait_live()
                operations = [name for name, _ in requests[checkpoint:] if name in ("start", "stop")]
                assert operations[:2] == ["stop", "start"], operations

                # A delayed stop is completed before opening the next camera session.
                hold_response("/api/sdk/stop")
                page.locator("#cameraStop").click()
                page.wait_for_function("window.held")
                checkpoint = len(requests)
                page.locator("#cameraStart").click()
                page.wait_for_timeout(100)
                assert not any(name == "start" for name, _ in requests[checkpoint:])
                page.evaluate("window.release();window.restore()")
                wait_live()

                # A frame from the old session must not strand the replacement stream.
                hold_response("/api/sdk/frame")
                page.wait_for_function("window.held")
                page.locator("#cameraStop").click()
                page.locator("#cameraStart").click()
                page.wait_for_function("sdkActive && !cameraStarting")
                page.evaluate("window.release();window.restore()")
                wait_live()
                mode["error"] = "SDK frame unavailable"
                mode["error_path"] = "frame"
                page.wait_for_function("document.querySelector('#status').textContent.includes('Camera stopped: SDK frame unavailable')")
                assert page.locator("#cameraMethod").is_enabled()
                mode["error"] = None
                page.locator("#cameraStart").click()
                wait_live()
                page.locator(".photo").click()
                page.wait_for_function("!sdkActive")
                page.wait_for_timeout(100)
                assert requests[-1][0] == "stop"
                # Keepalive teardown is sent explicitly, not left to track destruction.
                page.locator("#cameraStart").click()
                wait_live()
                checkpoint = len(requests)
                page.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide'))")
                page.wait_for_function("!sdkActive")
                page.wait_for_timeout(100)
                assert any(name == "stop" for name, _ in requests[checkpoint:])
                assert page.evaluate("window.webcamRequests") == 0
                assert not errors, errors
                browser.close()
                print("SDK browser PASS: explicit SDK selection, exact IDs, real frame analysis/immediate coalesced settings, original snapshot, missing SDK/USB/start/frame recovery, late-start cancellation, serialized stop/restart, restart during frame, photo/pagehide stop, no webcam fallback")
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    main()
