"""Run tests/ui/checks.js inside headless Chrome against a running daemon, over the DevTools protocol.
    python tests/ui/cdp.py http://localhost:8080 out/003_ObjectDetectionQ_2_640x384.wpk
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

URL = sys.argv[1].rstrip('/'); WPK = sys.argv[2]
HERE = os.path.dirname(os.path.abspath(__file__))
CHROME = os.environ.get('CHROME', '/usr/bin/google-chrome'); PORT = 9333
chrome = subprocess.Popen([CHROME, '--headless=new', '--disable-gpu', '--no-sandbox', f'--remote-debugging-port={PORT}',
                           '--window-size=1280,1000', 'about:blank'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try:
            tabs = json.load(urllib.request.urlopen(f'http://127.0.0.1:{PORT}/json')); break
        except Exception:
            time.sleep(0.2)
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
    send('Runtime.enable'); send('Page.navigate', url=URL + '/#status'); time.sleep(3)
    wpk_b64 = base64.b64encode(open(WPK, 'rb').read()).decode()
    script = open(os.path.join(HERE, 'checks.js')).read().replace('__WPK_B64__', wpk_b64).replace('__WPK_NAME__', os.path.basename(WPK))
    r = send('Runtime.evaluate', expression=script, awaitPromise=True, returnByValue=True, timeout=240000)
    res = r.get('result', {}).get('value')
    if not isinstance(res, list):
        print('runner error:', json.dumps(r)[:800]); sys.exit(2)
    bad = 0
    for ok, name, detail in res:
        print(('PASS ' if ok else 'FAIL ') + name + (f'  [{detail}]' if detail else '')); bad += not ok
    if errors:
        print('page exceptions:', *errors, sep='\n  ')
    print(f'{len(res) - bad}/{len(res)} passed'); sys.exit(1 if bad or errors else 0)
finally:
    chrome.terminate()
