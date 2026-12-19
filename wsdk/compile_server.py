"""Compile service: ONNX in, .wpk out.

FlexWATCH keeps this behind a per-customer login on their server. Here it is a
small local HTTP service so it can run in the office, in CI, or on a laptop.
On this PC the 'compile' step is validation + optional INT8 quantisation with
onnxruntime; swapping the Novatek toolchain in means replacing compile_onnx()
in ToolchainOnnx with a class that shells out to the vendor converter and
returns model.bin with backend='vendor_ai'.

    python -m wsdk.compile_server --port 8090 --calib ../novatek-npu/data/calib
    curl -F onnx=@yolov8n.onnx -F cfg=@model.cfg -F labels=@labels.txt \
         -F name=ObjectDetection -F index=2 http://localhost:8090/compile -o out.wpk
"""
import argparse
import glob
import time
import io
import json
import os
import shutil
import tempfile
from email.parser import BytesParser
from email.policy import default as email_default
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import pkg, __version__


from . import toolchains

FEEDBACK_DIR = os.environ.get('WSDK_FEEDBACK_DIR', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'feedback', 'inbox'))


TOOLCHAINS = {}    # target -> Toolchain instance
CALIB = None
API_KEYS = {}      # api key -> {'customer': id, 'sign_key': secret}; empty = open service (dev)
EVAL_IMAGES = None


def load_keys(path):
    """keys file: one line per customer  <api_key> <customer_id> <sign_key>"""
    out = {}
    for line in open(path):
        parts = line.split()
        if len(parts) >= 3 and not line.startswith('#'):
            out[parts[0]] = {'customer': parts[1], 'sign_key': parts[2]}
    return out


def toolchain_for(target):
    if target not in TOOLCHAINS:
        TOOLCHAINS[target] = toolchains.get(target, calib_dir=CALIB)
    return TOOLCHAINS[target]


def compile_request(fields, files, out_path, customer=None):
    tc = toolchain_for(fields.get('target', 'pc'))
    name = fields.get('name', 'Model')
    index = int(fields.get('index', '1')); version = int(fields.get('version', '1'))
    quantize = fields.get('quantize', '0') == '1'
    do_eval = fields.get('eval', '0') == '1'
    cfg_text = files['cfg'].decode()
    cfg = pkg.parse_cfg(cfg_text)
    labels = [l.strip() for l in files['labels'].decode().splitlines() if l.strip()]
    with tempfile.TemporaryDirectory() as td:
        onnx_path = os.path.join(td, 'in.onnx')
        open(onnx_path, 'wb').write(files['onnx'])
        model_path, info = tc.compile_onnx(onnx_path, cfg, td, quantize)
        pp = None
        if files.get('postproc'):
            pp = os.path.join(td, 'postproc.py'); open(pp, 'wb').write(files['postproc'])
        if do_eval and EVAL_IMAGES and tc.name == 'onnx':   # device blobs are evaluated on the board, not here
            from .eval import evaluate
            ed = os.path.join(td, 'evalpkg'); os.makedirs(ed)
            open(os.path.join(ed, 'model.cfg'), 'w').write(cfg_text)
            open(os.path.join(ed, 'labels.txt'), 'w').write('\n'.join(labels) + '\n')
            json.dump({'name': name, 'files': {os.path.basename(model_path): {}}}, open(os.path.join(ed, 'manifest.json'), 'w'))
            shutil.copy(model_path, os.path.join(ed, os.path.basename(model_path)))
            if pp:
                shutil.copy(pp, os.path.join(ed, 'postproc.py'))
            info['report'] = evaluate(onnx_path, ed, EVAL_IMAGES)
        extra = {'compile': info}
        if customer:
            extra['customer'] = customer['customer']
        manifest = pkg.build(out_path, model_path, cfg_text, labels, name, version, index,
                             backend=tc.name, postproc_path=pp, extra=extra,
                             target=tc.target, sign_key=customer and customer['sign_key'],
                             key_id=customer and customer['customer'] or 'default')
    return manifest


def parse_multipart(headers, body):
    msg = BytesParser(policy=email_default).parsebytes(
        b'Content-Type: ' + headers['Content-Type'].encode() + b'\r\n\r\n' + body)
    fields, files = {}, {}
    for part in msg.iter_parts():
        n = part.get_param('name', header='content-disposition')
        if part.get_filename():
            files[n] = part.get_payload(decode=True)
        else:
            fields[n] = part.get_payload(decode=True).decode()
    return fields, files


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *a):
        print('[compile]', fmt % a)

    def _send(self, code, body, ctype='application/json'):
        self.send_response(code); self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        if self.path == '/feedback':
            os.makedirs(FEEDBACK_DIR, exist_ok=True)
            items = []
            for fn in sorted(os.listdir(FEEDBACK_DIR))[-200:]:
                try:
                    b = json.load(open(os.path.join(FEEDBACK_DIR, fn)))
                    items.append({'file': fn, 'ts': b.get('ts'), 'category': b.get('category'), 'comment': b.get('comment', '')[:200],
                                  'device': b.get('diag', {}).get('health', {}).get('host'), 'version': b.get('diag', {}).get('health', {}).get('version'),
                                  'status': b.get('status', 'new')})
                except Exception:  # noqa
                    pass
            return self._send(200, json.dumps(items, ensure_ascii=False).encode())
        self._send(200, json.dumps({'service': 'wsdk-compile', 'version': __version__, 'targets': sorted(toolchains.REGISTRY),
                                    'configured': [t for t, c in toolchains.REGISTRY.items() if getattr(c, 'cmd', 1)]}).encode())

    def do_POST(self):
        body = self.rfile.read(int(self.headers['Content-Length']))
        if self.path == '/feedback':
            try:
                b = json.loads(body); b['received'] = time.strftime('%Y-%m-%dT%H:%M:%S'); b['status'] = 'new'
                os.makedirs(FEEDBACK_DIR, exist_ok=True)
                host = (b.get('diag', {}).get('health', {}).get('host') or 'unknown')[:40]
                fn = f"{b.get('ts', b['received'])}_{host}.json"
                json.dump(b, open(os.path.join(FEEDBACK_DIR, fn), 'w'), ensure_ascii=False, indent=1)
                print('[feedback]', fn, b.get('category'), b.get('comment', '')[:80])
                return self._send(200, json.dumps({'ok': True, 'file': fn}).encode())
            except Exception as e:  # noqa
                return self._send(400, json.dumps({'error': str(e)}).encode())
        if self.path != '/compile':
            return self._send(404, b'{"error":"not found"}')
        customer = None
        if API_KEYS:
            customer = API_KEYS.get(self.headers.get('X-Api-Key', ''))
            if not customer:
                return self._send(401, b'{"error":"bad or missing X-Api-Key"}')
        try:
            fields, files = parse_multipart(self.headers, body)
            for k in ('onnx', 'cfg', 'labels'):
                if k not in files:
                    raise ValueError(f'missing file field {k}')
            cfg = pkg.parse_cfg(files['cfg'].decode())
            fn = pkg.package_name(int(fields.get('index', '1')), fields.get('name', 'Model'),
                                  int(fields.get('version', '1')), int(cfg['WIDTH']), int(cfg['HEIGHT']))
            with tempfile.TemporaryDirectory() as td:
                out = os.path.join(td, fn)
                manifest = compile_request(fields, files, out, customer)
                data = open(out, 'rb').read()
            self.send_response(200); self.send_header('Content-Type', 'application/gzip')
            self.send_header('Content-Disposition', f'attachment; filename="{fn}"')
            self.send_header('X-Manifest', json.dumps(manifest)); self.send_header('Content-Length', str(len(data)))
            self.end_headers(); self.wfile.write(data)
        except Exception as e:  # noqa
            self._send(400, json.dumps({'error': str(e)}).encode())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=8090)
    ap.add_argument('--calib', help='folder of .jpg used for INT8 calibration when quantize=1')
    ap.add_argument('--eval', help='folder of .jpg for the quantisation report when eval=1')
    ap.add_argument('--keys', help='customer keys file: <api_key> <customer_id> <sign_key> per line')
    a = ap.parse_args()
    global API_KEYS, EVAL_IMAGES, CALIB
    CALIB = a.calib; EVAL_IMAGES = a.eval
    if a.keys:
        API_KEYS = load_keys(a.keys); print('customers:', [v['customer'] for v in API_KEYS.values()])
    print(f'compile service on http://0.0.0.0:{a.port}/compile  targets={sorted(toolchains.REGISTRY)}')
    ThreadingHTTPServer(('0.0.0.0', a.port), Handler).serve_forever()


if __name__ == '__main__':
    main()
