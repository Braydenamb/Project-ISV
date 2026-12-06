"""Browser regression for best-start ordering and delayed-response overrides.

Run: PYTHONPATH=. .venv/bin/python tests/auto_detection_browser_smoke.py
Recommendation is controlled here to deterministically exercise slow races;
analysis and the dashboard use the real server. robust_browser_smoke uses real recommendations.
"""
import json
from pathlib import Path
import tempfile
import threading

import cv2
import numpy as np
from playwright.sync_api import sync_playwright
from web_app import create_server


RECOMMENDATION = dict(mode="classic", threshold=73, min_area=30, blur=5,
                      auto_selection=dict(reason="Controlled best-start", score=0.9, candidates=[]))


def main():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        image = np.zeros((160, 240, 3), dtype=np.uint8)
        cv2.ellipse(image, (100, 80), (25, 10), 0, 0, 360, (220, 220, 220), -1)
        for name in ("a.png", "b.png"):
            assert cv2.imwrite(str(root / name), image)
        server = create_server(root, root / "exports", 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path="/usr/bin/chromium", headless=True,
                                            args=["--no-sandbox"])
                def opened(hold=False, failure=False):
                    page = browser.new_page()
                    page.set_default_timeout(5000)
                    page.route("**/api/recommend", lambda route: route.fulfill(
                        status=503 if failure else 200, content_type="application/json",
                        body=json.dumps({"error": "offline"} if failure else RECOMMENDATION)))
                    page.add_init_script("""window.posts=[];window.held=false;
                        const original=window.fetch;
                        window.fetch=async(path,options)=>{
                            if(options?.method==='POST')window.posts.push({path,body:JSON.parse(options.body)});
                            const response=await original(path,options);
                            if(path==='/api/recommend' && HOLD){window.held=true;await new Promise(r=>window.release=r);}
                            return response;
                        };""".replace("HOLD", "true" if hold else "false"))
                    page.goto(f"http://127.0.0.1:{server.server_port}")
                    return page
                page = opened(hold=True)
                page.wait_for_function("window.held")
                assert page.locator("#save").is_disabled()
                assert page.evaluate("window.posts.map(p=>p.path)") == ["/api/recommend"]
                page.evaluate("window.release()")
                page.wait_for_function("current()?.result && !photoBusy && !current().bestPending")
                assert page.evaluate("current().params.mode") == "classic"
                assert page.evaluate("current().params.threshold") == 73
                assert "Controlled best-start" in page.locator("#autoBestStatus").inner_text()
                assert "Standard" in page.locator("#autoBestStatus").inner_text()
                assert page.evaluate("window.posts.map(p=>p.path)") == ["/api/recommend", "/api/analyze"]
                page.evaluate("""()=>{const data={...current().result,review_count:25000,
                    review_regions:Array.from({length:25000},()=>({reason:'rejected_noise',x:1,y:2,width:3,height:4}))};render(data)}""")
                assert page.locator("#reviewRegions tr").count() == 200
                assert "25000" in (page.locator("#reviewLimit").text_content() or "")
                assert page.locator("#reviewCount").inner_text() == "25000"
                page.evaluate("window.held=false")
                page.locator("#next").click()
                page.wait_for_function("window.posts.filter(p=>p.path==='/api/recommend').length===2 && window.held")
                page.evaluate("window.release()")
                page.wait_for_function("active===1 && current().result && !photoBusy && !current().bestPending")
                page.locator("#previous").click()
                page.wait_for_function("active===0 && !photoBusy")
                assert page.evaluate("window.posts.filter(p=>p.path==='/api/recommend').length") == 2
                page.close()
                for change, expected in (("threshold", 91), ("mode", "classic"), ("minimum", 19), ("roi", [1, 2, 100, 90])):
                    page = opened(hold=True)
                    page.wait_for_function("window.held")
                    if change == "threshold":
                        page.locator("#thresholdNumber").fill("91")
                    elif change == "mode":
                        page.locator("#detectionMode").select_option("classic")
                    elif change == "minimum":
                        page.locator("#advanced > summary").click()
                        page.locator("#minimum").fill("19")
                        # Typing itself wins, even before blur or change.
                    else:
                        page.evaluate("current().params.roi=[1,2,100,90];changed()")
                    page.evaluate("window.release()")
                    page.wait_for_function("current()?.result && !photoBusy && !current().bestPending")
                    key = {"threshold": "threshold", "mode": "mode", "minimum": "min_area", "roi": "roi"}[change]
                    assert page.evaluate(f"current().params.{key}") == expected
                    if change != "threshold":
                        assert page.evaluate("current().params.threshold") != 73
                    page.close()
                # A response for an abandoned selection cannot leak into either photo.
                page = opened(hold=True)
                page.wait_for_function("window.held")
                page.evaluate("window.releaseFirst=window.release;window.held=false")
                page.locator("#next").click()
                page.wait_for_function("active===1 && window.held")
                page.evaluate("window.release()")
                page.wait_for_function("current()?.result && !photoBusy && !current().bestPending")
                page.evaluate("window.releaseFirst()")
                page.locator("#previous").click()
                page.wait_for_function("active===0 && current()?.result && !photoBusy")
                assert page.evaluate("current().params.threshold") == 127
                assert "choosing" not in page.locator("#autoBestStatus").inner_text()
                assert page.evaluate("window.posts.filter(p=>p.path==='/api/recommend').length") == 2
                # Explicit retry can choose both parameters on the existing photo.
                page.evaluate("window.held=false")
                page.locator("#technicalTools > summary").click()
                page.locator("#autoBest").click()
                page.wait_for_function("window.held")
                assert page.locator("#save").is_disabled()
                page.evaluate("window.release()")
                page.wait_for_function("!photoBusy && !current().bestPending && !current().pending")
                assert page.evaluate("current().params.threshold") == 73
                page.close()
                page = opened(failure=True)
                page.wait_for_function("current()?.result && !photoBusy && !current().bestPending")
                assert page.evaluate("current().params.threshold") == 127
                assert "unavailable" in page.locator("#autoBestStatus").inner_text()
                assert page.evaluate("window.posts.filter(p=>p.path==='/api/recommend').length") == 1
                page.close()
                browser.close()
                print("Auto detection browser PASS: recommendation before analysis, save guard, reason, once per photo, manual races, bounded review DOM, failure fallback")
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    main()
