"""Focused result-first UI check against a real temporary server.
Run: PYTHONPATH=. .venv/bin/python tests/user_results_browser_smoke.py
"""
import os
from pathlib import Path
import tempfile
import threading

import cv2
import numpy as np
from playwright.sync_api import sync_playwright
from web_app import create_server


def main():
    with tempfile.TemporaryDirectory(dir=os.environ.get('TMPDIR')) as directory:
        root = Path(directory)
        image = np.zeros((360, 520, 3), np.uint8)
        for x in (60, 180, 300, 420):
            cv2.ellipse(image, (x, 40), (28, 9), 0, 0, 360, (220,)*3, -1)
        for row in range(6):
            for col in range(5):
                cv2.ellipse(image, (100+44*col, 110+16*row), (28, 9), 0, 0, 360, (220,)*3, -1)
        cv2.circle(image, (450, 290), 2, (220,)*3, -1)
        cv2.imwrite(str(root / 'touching.png'), image)
        server = create_server(root, root / 'exports', 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path='/usr/bin/chromium', headless=True,
                                            args=['--no-sandbox'])
                page = browser.new_page(viewport={'width': 1400, 'height': 1000})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f'http://127.0.0.1:{server.server_port}')
                ready = 'current()?.result && !photoBusy && !current().pending && !current().bestPending && viewer.dataset.ready==="true"'
                page.wait_for_function(ready)
                # Use a deterministic real segmentation configuration, not fabricated results.
                page.evaluate('Object.assign(current().params,{mode:"classic",threshold:127,min_area:30,blur:0});changed()')
                page.wait_for_function(ready)
                result = page.evaluate('current().result')
                uncertain = sum(not r['reason'].startswith('rejected') for r in result['review_regions'])
                assert uncertain > 0, 'Seed must exercise a genuinely unresolved group'
                assert result['review_count'] > uncertain, 'Seed must distinguish noise from overlap'
                assert page.locator('#overlapCount').inner_text() == str(result['remaining_uncertain_groups'])
                assert page.locator('#reviewCount').text_content() == str(result['review_count'])
                assert page.locator('#resultTitle').inner_text() == 'Partial count'
                assert page.locator('#reviewWarning').inner_text() == 'Some overlapping grains are still unclear. This count may be incomplete.'
                assert page.locator('#sizeLabel').inner_text() == 'Average grain area'
                assert 'px²' in page.locator('#sizeSummary').inner_text()
                assert page.locator('#histogram').is_visible()
                for selector in ('#detectionMode', '#threshold', '#foregroundDiagnostics', '#reviewDetails',
                                 '#mean', '#autoBestStatus', '[data-view="binary"]', '#overlayLegend'):
                    assert not page.locator(selector).is_visible(), selector
                assert page.locator('.tabs button:visible').all_text_contents() == ['Results', 'Original']
                assert 'threshold' not in page.locator('body').inner_text().lower()
                page.locator('#technicalTools > summary').click()
                assert page.locator('#detectionMode').is_visible()
                page.locator('#roiX').fill('10')
                page.locator('#roiY').fill('20')
                page.locator('#roiW').fill('300')
                page.locator('#roiH').fill('200')
                page.locator('#roiApply').focus()
                page.keyboard.press('Enter')
                page.wait_for_function(ready)
                assert page.evaluate('current().params.roi') == [10, 20, 300, 200]
                page.locator('#roiW').fill('9999')
                page.locator('#roiApply').focus()
                page.keyboard.press('Enter')
                assert page.locator('#roiW').get_attribute('aria-invalid') == 'true'
                assert page.evaluate('current().params.roi') == [10, 20, 300, 200]
                page.locator('#reset').click()
                page.wait_for_function(ready)
                assert page.locator('#roiX').input_value() == '0'
                assert page.locator('#roiW').input_value() == '520'
                page.locator('#foregroundDiagnostics').wait_for(state='visible')
                page.locator('[data-view="binary"]').click()
                page.wait_for_function('viewer.dataset.ready==="true"')
                page.locator('#technicalTools > summary').click()
                page.wait_for_function('view==="overlay" && !document.body.classList.contains("technical-mode")')
                assert page.locator('[data-view="overlay"]').get_attribute('aria-pressed') == 'true'
                # Pending edits never advertise the old partial result as current.
                page.evaluate('invalidate()')
                assert page.locator('#resultTitle').inner_text() == 'Analyzing…'
                page.evaluate('analyze()')
                page.wait_for_function(ready)
                assert page.locator('#resultTitle').inner_text() == 'Partial count'
                page.locator('#addScale').click()
                assert page.locator('#scaleMmPerPx').is_visible()
                page.locator('#scaleMmPerPx').fill('1000001')
                page.locator('#scaleReference').fill('Measured reference')
                page.locator('#applyScale').click()
                assert page.locator('#scaleMmPerPx').get_attribute('aria-invalid') == 'true'
                assert page.locator('#resultTitle').inner_text() != 'Analyzing…'
                assert not page.locator('#save').is_disabled()
                page.locator('#scaleMmPerPx').fill('0.01')
                page.locator('#scaleReference').fill('Measured reference')
                page.locator('#applyScale').click()
                page.wait_for_function(ready)
                assert page.locator('#scaleMmPerPx').get_attribute('aria-invalid') == 'false'
                expected = page.evaluate('current().result.particles.reduce((s,p)=>s+p.area_px2,0)/current().result.particles.length*0.0001')
                assert expected > 0
                assert 'mm²' in page.locator('#sizeSummary').inner_text()
                assert 'mm²' in page.locator('#histogramUnit').inner_text()
                page.locator('#save').click()
                page.wait_for_function('current().saved && !!current().downloadUrl')
                link = page.locator('#downloadExport')
                assert link.is_visible()
                response = page.request.get(link.evaluate('(el)=>el.href'))
                assert response.ok and len(response.body()) > 0
                page.locator('#photoUpload').set_input_files(str(root / 'touching.png'))
                page.wait_for_function('!importBusy && photos.length===2')
                page.wait_for_function(ready)
                page.locator('#calibration').evaluate('(el)=>el.open=false')
                page.set_viewport_size({'width': 390, 'height': 844})
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), 'Mobile overflow'
                screenshot = Path(os.environ.get('TMPDIR', str(root))) / 'user-results.png'
                page.screenshot(path=str(screenshot), full_page=True)
                assert not errors, errors
                print(f'PASS: partial count {uncertain}, review total {result["review_count"]}; disclosure, pending state, scale, save/download, import, mobile, no JS errors. Screenshot: {screenshot}')
                browser.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == '__main__':
    main()
