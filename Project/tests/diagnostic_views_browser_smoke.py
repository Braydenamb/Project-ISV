"""Focused real-server diagnostic views smoke. Run: PYTHONPATH=. .venv/bin/python tests/diagnostic_views_browser_smoke.py"""
import base64
from pathlib import Path
import tempfile
import threading
from typing import Any

import cv2
import numpy as np
from playwright.sync_api import sync_playwright

from particle_counter import analyze
from web_app import create_server


def decode(source):
    image = cv2.imdecode(np.frombuffer(base64.b64decode(source.split(',', 1)[1]), np.uint8), cv2.IMREAD_UNCHANGED)
    assert image is not None
    return image


def main():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        image = np.zeros((240, 360, 3), np.uint8)
        for center in ((65, 65), (170, 65), (120, 165), (145, 165)):
            cv2.ellipse(image, center, (23, 9), 15, 0, 360, (225, 225, 225), -1)
        cv2.circle(image, (285, 165), 30, (225, 225, 225), 2)
        assert cv2.imwrite(str(root / 'sample.png'), image)
        server = create_server(root, root / 'exports', 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path='/usr/bin/chromium', headless=True, args=['--no-sandbox'])
                page = browser.new_page(viewport={'width': 1400, 'height': 1000})
                errors, urls = [], []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('request', lambda request: urls.append(request.url))
                page.goto(f'http://127.0.0.1:{server.server_port}')
                page.wait_for_function('current()?.result && !photoBusy && !current().bestPending')
                assert 'binary' in page.evaluate('current().result.images'), 'Raw binary image missing from real API'
                for mode in ('classic', 'robust'):
                    params: dict[str, Any] = dict(mode=mode, threshold=83 if mode == 'robust' else 127,
                                  min_area=30, blur=0, invert=False, roi=[30, 20, 300, 200])
                    page.evaluate('(params)=>{Object.assign(current().params,params);changed();}', params)
                    page.wait_for_function('!photoBusy && !current().pending && viewer.dataset.ready==="true"')
                    result = page.evaluate('current().result')
                    expected = analyze(image, **params)
                    raw = decode(result['images']['binary'])
                    padded = np.zeros(image.shape[:2], np.uint8)
                    x, y, w, h = expected['roi']
                    padded[y:y+h, x:x+w] = expected['binary']
                    assert raw.shape == image.shape[:2]
                    np.testing.assert_array_equal(raw, padded)
                    np.testing.assert_array_equal(decode(result['images']['review_overlay']), expected['review_overlay'])
                    assert result['foreground_diagnostics'] == expected['foreground_diagnostics']
                    assert int(page.locator('#reviewCount').inner_text()) == len(result['review_regions'])
                    for view in ('binary', 'review_overlay', 'original', 'mask_numbered', 'overlay'):
                        page.locator(f'[data-view="{view}"]').click()
                        page.wait_for_function('viewer.dataset.ready==="true"')
                        assert page.evaluate('[viewer.width,viewer.height]') == [360, 240]
                        assert page.locator(f'[data-view="{view}"]').get_attribute('aria-pressed') == 'true'
                        if view in ('binary', 'review_overlay'):
                            pixels = page.evaluate('Array.from(ctx.getImageData(0,0,viewer.width,viewer.height).data)')
                            rgba = np.asarray(pixels, np.uint8).reshape(240, 360, 4)
                            decoded = decode(result['images'][view])
                            rgb = cv2.cvtColor(decoded, cv2.COLOR_GRAY2RGB if decoded.ndim == 2 else cv2.COLOR_BGR2RGB)
                            np.testing.assert_array_equal(rgba[:, :, :3], rgb)
                    # A late previous image load must not overwrite the latest tab.
                    page.evaluate('''()=>{const Native=window.Image;window.previewLoads=[];
                        window.Image=function(){const image=new Native();Object.defineProperty(image,'onload',{
                            set(callback){image.addEventListener('load',()=>window.previewLoads.push(callback));}});return image;};
                        document.querySelector('[data-view="binary"]').click();
                        document.querySelector('[data-view="review_overlay"]').click();window.Image=Native;}''')
                    page.wait_for_function('window.previewLoads.length===2')
                    page.evaluate('window.previewLoads[1]();window.previewLoads[0]()')
                    pixels = page.evaluate('Array.from(ctx.getImageData(0,0,viewer.width,viewer.height).data)')
                    rgb = cv2.cvtColor(decode(result['images']['review_overlay']), cv2.COLOR_BGR2RGB)
                    np.testing.assert_array_equal(np.asarray(pixels, np.uint8).reshape(240, 360, 4)[:, :, :3], rgb)
                assert 'yellow' in page.locator('#viewExplanation').inner_text().lower()
                assert page.locator('#foregroundDiagnostics').text_content()
                page.evaluate('()=>{const data={...current().result,review_regions:[],review_count:0};render(data);}')
                assert 'not' in (page.locator('#reviewEmpty').text_content() or '').lower()
                for width in (320, 390, 768):
                    page.set_viewport_size({'width': width, 'height': 844})
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), f'Overflow at {width}px'
                    for view in ('binary', 'review_overlay'):
                        button = page.locator(f'[data-view="{view}"]')
                        button.focus()
                        button.press('Enter')
                        assert button.evaluate('el=>document.activeElement===el')
                        assert button.get_attribute('aria-pressed') == 'true'
                # Exercise the common preview cap after padding a nonzero-origin ROI.
                large = cv2.resize(image, (1800, 1200), interpolation=cv2.INTER_NEAREST)
                assert cv2.imwrite(str(root / 'large.png'), large)
                server.photos.append(root / 'large.png')
                large_params = dict(mode='classic', threshold=127, min_area=30, blur=0,
                                    invert=False, roi=[150, 100, 1500, 1000])
                response = page.request.post(f'http://127.0.0.1:{server.server_port}/api/analyze',
                                             data={'id': 1, **large_params})
                assert response.ok, response.text()
                large_result = response.json()
                expected_large = analyze(large, threshold=127, min_area=30, blur=0,
                                         roi=[150, 100, 1500, 1000])
                full = np.zeros(large.shape[:2], np.uint8)
                full[100:1100, 150:1650] = expected_large['binary']
                for view, source in (('binary', full), ('review_overlay', expected_large['review_overlay'])):
                    expected_preview = cv2.resize(source, None, fx=1400 / 1800, fy=1400 / 1800)
                    np.testing.assert_array_equal(decode(large_result['images'][view]), expected_preview)
                assert not errors, errors
                assert not any('/api/camera/' in url or '/api/sdk/' in url for url in urls)
                browser.close()
                print('Diagnostic views PASS: real Standard/Robust API, exact ROI padding and review pixels, coordinate alignment, tab-load race, counts, keyboard focus, 320/390/768px layout, no JS errors or camera calls')
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == '__main__':
    main()
