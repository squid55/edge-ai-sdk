"""Run a check script inside headless Chrome against a running page, over the DevTools protocol.
    python tests/ui/cdp.py http://localhost:8080 out/003_ObjectDetectionQ_2_640x384.wpk          # admin page, tests/ui/checks.js
    python tests/ui/cdp.py http://localhost:8095 tests/ui/imager.js model.onnx labels.txt        # any script + files (__F0_B64__, __F0_NAME__ ...)
Prints one line per check and exits non-zero if any failed. Needs google-chrome and websocket-client.
"""
import base64
import json
import os
import subprocess
import sys
import time
import urllib.request

from websocket import create_connection

URL = sys.argv[1].rstrip('/')
if sys.argv[2].endswith('.js'):
    JS, FILES, HASH = sys.argv[2], sys.argv[3:], ''
else:
    JS, FILES, HASH = None, [sys.argv[2]], '/#status'
HERE = os.path.dirname(os.path.abspath(__file__))
CHROME = os.environ.get('CHROME', '/usr/bin/google-chrome'); PORT = 9333
import tempfile


def start_chrome():
    # own profile dir + no /dev/shm: a cold CI runner sometimes took longer than 20 s, or never opened the debug port
    return subprocess.Popen([CHROME, '--headless=new', '--disable-gpu', '--no-sandbox', '--disable-dev-shm-usage', f'--remote-debugging-port={PORT}',
                             f'--user-data-dir={tempfile.mkdtemp(prefix="cdp-")}', '--window-size=1280,1000', 'about:blank'],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def wait_tabs(seconds):
    end = time.time() + seconds
    while time.time() < end:
        try:
            t = [x for x in json.load(urllib.request.urlopen(f'http://127.0.0.1:{PORT}/json', timeout=2)) if x.get('webSocketDebuggerUrl')]
            if t: return t
        except Exception:
            pass
        time.sleep(0.3)
    return None


chrome = start_chrome()
try:
    tabs = wait_tabs(45)
    if not tabs:                      # one restart before giving up
        chrome.kill(); chrome = start_chrome(); tabs = wait_tabs(45)
    if not tabs:
        sys.exit(f'chrome did not open its debugging port {PORT} (CHROME={CHROME})')
    ws = create_connection(tabs[0]['webSocketDebuggerUrl']); n = 0
    errors = []

    def send(method, **params):
        global n
        n += 1; ws.send(json.dumps({'id': n, 'method': method, 'params': params}))
        while True:
            m = json.loads(ws.recv())
            if m.get('id') == n:
                return m.get('result', m)
            if m.get('method') == 'Runtime.exceptionThrown':
                errors.append(m['params']['exceptionDetails'].get('exception', {}).get('description', '')[:300])
    send('Runtime.enable'); send('Page.navigate', url=URL + HASH); time.sleep(3)
    script = open(JS or os.path.join(HERE, 'checks.js')).read()
    for i, f in enumerate(FILES):
        b64 = base64.b64encode(open(f, 'rb').read()).decode()
        script = script.replace(f'__F{i}_B64__', b64).replace(f'__F{i}_NAME__', os.path.basename(f)).replace('__WPK_B64__', b64).replace('__WPK_NAME__', os.path.basename(f))
    if os.environ.get('SHOT'):
        shot = os.environ['SHOT']
    else:
        shot = None
    r = send('Runtime.evaluate', expression=script, awaitPromise=True, returnByValue=True, timeout=240000)
    res = r.get('result', {}).get('value')
    if not isinstance(res, list):
        print('runner error:', json.dumps(r)[:800]); sys.exit(2)
    if shot:
        open(shot, 'wb').write(base64.b64decode(send('Page.captureScreenshot', format='png')['data']))
    bad = 0
    for ok, name, detail in res:
        print(('PASS ' if ok else 'FAIL ') + name + (f'  [{detail}]' if detail else '')); bad += not ok
    if errors:
        print('page exceptions:', *errors, sep='\n  ')
    print(f'{len(res) - bad}/{len(res)} passed'); sys.exit(1 if bad or errors else 0)
finally:
    chrome.terminate()
