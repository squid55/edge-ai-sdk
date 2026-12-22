"""Wisecon Edge AI Imager: one screen on this PC. Pick the model, the camera, press Make -> "the file is ready".

    python -m wsdk.imager [--port 8095] [--out ~/WisecomEdgeAI] [--calib DIR] [--eval DIR] [--license FILE] [--no-browser]

Compiles locally with the same code as the compile service (the model never leaves this PC). --license FILE holds
"<customer_id> <sign_key>": packages are then signed for cameras that require it.
"""
import argparse, json, os, platform, shutil, subprocess, sys, threading, time, urllib.request, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from . import compile_server as cs, toolchains, pkg, __version__

HERE = os.path.dirname(os.path.abspath(__file__)); WEB = os.path.join(HERE, 'web')
OUT = os.path.expanduser('~/WiseconEdgeAI'); LICENSE = None; EVAL_ARG = None
JOBS = {}; LOCK = threading.Lock()


def cards():
    """Removable, mounted volumes the user can copy a file to."""
    out = []
    try:
        if sys.platform.startswith('linux'):
            j = json.loads(subprocess.run(['lsblk', '-J', '-o', 'NAME,RM,MOUNTPOINT,LABEL,SIZE,TYPE'], capture_output=True, text=True).stdout)
            def walk(devs, rm=False):
                for d in devs:
                    r = rm or bool(d.get('rm')) or d.get('rm') == '1'
                    if r and d.get('mountpoint'):
                        out.append({'path': d['mountpoint'], 'label': d.get('label') or d['name'], 'size': d.get('size')})
                    walk(d.get('children', []), r)
            walk(j.get('blockdevices', []))
        elif sys.platform == 'darwin':
            for v in os.listdir('/Volumes'):
                p = os.path.join('/Volumes', v)
                if v != 'Macintosh HD' and os.path.ismount(p) and os.access(p, os.W_OK):
                    out.append({'path': p, 'label': v, 'size': ''})
        elif os.name == 'nt':
            r = subprocess.run(['wmic', 'logicaldisk', 'where', 'drivetype=2', 'get', 'deviceid,volumename,size'], capture_output=True, text=True).stdout
            for line in r.splitlines()[1:]:
                parts = line.split()
                if parts:
                    out.append({'path': parts[0] + '\\', 'label': ' '.join(parts[2:]) or parts[0], 'size': parts[1] if len(parts) > 1 else ''})
    except Exception as e:  # noqa
        print('[imager] cards:', e)
    return out


STEP_NAMES = [('preflight', 'Check'), ('compile', 'Convert'), ('eval', 'Verify'), ('sign', 'Package')]


def command_for(fields, names):
    from .support import tool_name
    parts = [tool_name(), f"--onnx {names.get('onnx', 'model.onnx')}"] + ([f"--labels {names['labels']}"] if names.get('labels') else []) + [
             f"--name {fields['name']}", f"--index {fields['index']}"]
    if fields.get('target', 'pc') != 'pc': parts.append(f"--target {fields['target']}")
    if fields.get('quantize') == '0': parts.append('--no-quantize')
    if names.get('cfg'): parts.append(f"--cfg {names['cfg']}")
    if cs.CALIB: parts.append(f'--calib {cs.CALIB}')
    if EVAL_ARG: parts.append(f'--eval {EVAL_ARG}')
    return ' '.join(parts)


def run_job(job, fields, files):
    steps = job['steps'] = [{'key': k, 'name': n, 'status': 'wait', 'detail': '', 'seconds': None} for k, n in STEP_NAMES]
    t = {}
    def step(key): return next(x for x in steps if x['key'] == key)
    def progress(stage, **kw):
        if stage == 'preflight': step('preflight')['status'] = 'run'; t['preflight'] = time.time(); job['stage'] = 'Checking'
        elif stage == 'preflight.done':
            f = kw['facts']; sh = f['input']['shape']
            step('preflight').update(status='ok', detail=f"opset {f['opset']}, input {sh[3]}x{sh[2]}, {kw['labels']} classes, {f['nodes']} operations", seconds=round(time.time() - t['preflight'], 1))
        elif stage == 'compile':
            step('compile').update(status='run', name='Convert INT8' if kw['quantize'] else 'Convert FP32'); t['compile'] = time.time(); job['stage'] = 'Converting'
        elif stage == 'compile.done':
            i = kw['info']; o = i.get('ops') or {}
            step('compile').update(status='ok', seconds=round(time.time() - t['compile'], 1),
                                   detail=(f"converted by the {i['device_model']} toolchain" if i.get('device_model') else f"{o.get('int8', 0)} Conv/MatMul to INT8, {o.get('fp32', 0)} operations stay FP32" if i.get('quantized') else 'kept as FP32') + (f"  {len(i['warnings'])} note(s)" if i.get('warnings') else ''))
        elif stage == 'eval': step('eval')['status'] = 'run'; t['eval'] = time.time(); job['stage'] = 'Verifying'
        elif stage == 'eval.done':
            v = kw['verdict']; r = kw.get('report') or {}
            step('eval').update(status='ok' if v['level'] != 'FAIL' else 'bad', seconds=round(time.time() - t.get('eval', time.time()), 1),
                                detail=f"{v['level']}  {v['reason']}" + (f"  ({r.get('ref_ms')} to {r.get('test_ms')} ms on this PC)" if r.get('test_ms') else ''))
        elif stage == 'sign':
            step('sign').update(status='ok', seconds=0.0, detail=('signed, ' + LICENSE['customer']) if LICENSE else 'unsigned (test only)')
    try:
        job['command'] = command_for(fields, job.get('names', {}))
        from .ptexport import prepare, is_pt
        if is_pt(files['onnx']): job['stage'] = 'Exporting .pt to ONNX'
        files['onnx'], files['labels'], prep = prepare(files['onnx'], files.get('labels'), files['cfg'].decode(), cfg_auto=job.get('cfg_auto', False))
        files['cfg'] = prep['cfg']
        fn = pkg.package_name(int(fields['index']), fields['name'], int(fields.get('version', 1)), int(cs.pkg.parse_cfg(files['cfg'].decode())['WIDTH']),
                              int(cs.pkg.parse_cfg(files['cfg'].decode())['HEIGHT']))
        os.makedirs(OUT, exist_ok=True); out = os.path.join(OUT, fn)
        manifest = cs.compile_request(fields, files, out, LICENSE, job, progress)
        job.update(status='done', file=out, size=os.path.getsize(out), manifest=manifest,
                   verdict=manifest['compile'].get('verdict'), warnings=manifest['compile'].get('warnings', []),
                   report=manifest['compile'].get('report'), stage='Done')
        notes = ([prep['warning']] if prep['warning'] else []) + (['Class names were read from the model: ' + ', '.join(prep['names'][:6])] if prep['labels_from'] == 'model' else [])
        job['warnings'] = (notes[:1] if prep['warning'] else []) + ([prep['cfg_note']] if prep['cfg_note'] else []) + list(job['warnings'])
        if prep['cfg_fitted']: job['cfg_fitted'] = list(prep['cfg_fitted'])
        job['labels_from'] = prep['labels_from']; job['class_names'] = prep['names'][:20]
    except cs.CompileError as e:
        job.update(status='failed', error=e.body, stage='Failed')
    except Exception as e:  # noqa
        job.update(status='failed', error={'what': 'internal error', 'why': str(e)[:300], 'fix': 'Check the model file and settings. If it happens again, report it'}, stage='Failed')
    if job['status'] == 'failed':
        for x in steps:
            if x['status'] == 'run': x.update(status='bad', detail=job['error'].get('what', ''))
    job['seconds'] = round(time.time() - job['t0'], 1)
    cs.job_save({k: v for k, v in job.items() if k != 't0'})


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype='application/json'):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code); self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        p = self.path.split('?')[0]
        if p == '/':
            return self._send(200, open(os.path.join(WEB, 'imager.html'), 'rb').read(), 'text/html; charset=utf-8')
        if p in ('/pico.min.css', '/wisecam.css', '/logo.jpg'):
            return self._send(200, open(os.path.join(WEB, p[1:]), 'rb').read(), 'image/jpeg' if p.endswith('.jpg') else 'text/css')
        if p == '/api/info':
            return self._send(200, {'version': __version__, 'out': OUT, 'targets': toolchains.targets(), 'signed': bool(LICENSE), 'customer': LICENSE and LICENSE['customer'], 'license_path': LICENSE and LICENSE['path'],
                                    'calib': cs.CALIB, 'calib_count': len([f for f in os.listdir(cs.CALIB) if f.endswith('.jpg')]) if cs.CALIB and os.path.isdir(cs.CALIB) else 0})
        if p == '/api/cameras':
            from .discover import find
            return self._send(200, find(1.5))
        if p == '/api/cards':
            return self._send(200, cards())
        if p.startswith('/api/job/'):
            j = JOBS.get(p.rsplit('/', 1)[1])
            return self._send(200 if j else 404, {k: v for k, v in j.items() if k != 't0'} if j else {'error': 'no such job'})
        if p.startswith('/api/bundle/'):
            jid = p.rsplit('/', 1)[1].replace('.zip', ''); j = JOBS.get(jid)
            if not j:
                return self._send(404, {'error': 'no such job'})
            from .support import bundle
            data = bundle(j)
            self.send_response(200); self.send_header('Content-Type', 'application/zip'); self.send_header('Content-Disposition', f'attachment; filename="support-{jid}.zip"')
            self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data); return
        if p.startswith('/api/response/'):
            jid = p.rsplit('/', 1)[1].replace('.ini', ''); j = JOBS.get(jid)
            if not j:
                return self._send(404, {'error': 'no such job'})
            from .support import write_response
            import tempfile
            f = fields = j.get('request', {}); n = j.get('names', {})
            with tempfile.NamedTemporaryFile('r', suffix='.ini', delete=False) as tf:
                write_response(tf.name, {'onnx': n.get('onnx', 'model.onnx'), 'labels': n.get('labels'), 'cfg': n.get('cfg'), 'name': f.get('name'), 'index': f.get('index'),
                                         'target': f.get('target', 'pc'), 'quantize': f.get('quantize', '1'), 'calib': cs.CALIB, 'eval': EVAL_ARG, 'out': OUT})
                data = open(tf.name, 'rb').read(); os.unlink(tf.name)
            self.send_response(200); self.send_header('Content-Type', 'text/plain; charset=utf-8'); self.send_header('Content-Disposition', f'attachment; filename="wisecon-{jid}.ini"')
            self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data); return
        if p.startswith('/jobs/'):
            return cs.Handler.do_GET(self)
        self._send(404, {'error': 'not found'})

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
        p = self.path
        if p == '/api/license':
            from .support import install_license
            fields, files = cs.parse_multipart(self.headers, body)
            try:
                global LICENSE
                LICENSE = install_license(files.get('license', b'').decode(errors='replace'))
            except ValueError as e:
                return self._send(400, {'error': str(e)})
            return self._send(200, {'ok': True, 'customer': LICENSE['customer'], 'path': LICENSE['path']})
        if p == '/api/make':
            fields, files = cs.parse_multipart(self.headers, body)
            cfg_auto = 'cfg' not in files
            if 'cfg' not in files:
                files['cfg'] = open(os.path.join(HERE, 'defaults', 'yolov8n_coco.cfg'), 'rb').read()
            fields.setdefault('quantize', '1'); fields.setdefault('eval', '1'); fields.setdefault('target', 'pc')
            name = fields.get('name', '').strip(); fields['name'] = name
            names = {k: fields.pop(k + '_name') for k in ('onnx', 'labels', 'cfg') if k + '_name' in fields}
            if not name or not name.isalnum():
                return self._send(400, {'error': {'what': 'bad name', 'why': 'letters and digits only', 'fix': 'For example Helmet or Fire2'}})
            jid = cs.secrets.token_hex(6)
            job = {'id': jid, 'status': 'running', 'stage': 'Queued', 't0': time.time(), 'ts': time.strftime('%Y-%m-%dT%H:%M:%S'),
                   'request': {k: fields[k] for k in ('name', 'index', 'target', 'quantize') if k in fields}, 'package': None, 'names': names, 'cfg_auto': cfg_auto}
            JOBS[jid] = job
            threading.Thread(target=run_job, args=(job, fields, files), daemon=True).start()
            return self._send(200, {'job': jid})
        d = json.loads(body or b'{}')
        j = JOBS.get(d.get('job', ''))
        if not j or j.get('status') != 'done':
            return self._send(400, {'error': 'Make the package first'})
        if p == '/api/open':
            cmd = {'linux': ['xdg-open', OUT], 'darwin': ['open', OUT]}.get(sys.platform.split('-')[0]) if os.name != 'nt' else ['explorer', OUT]
            try:
                subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception as e:  # noqa
                return self._send(200, {'ok': False, 'msg': str(e), 'path': OUT})
            return self._send(200, {'ok': True, 'path': OUT})
        if p == '/api/copy':
            card = d.get('card', '')
            if not os.path.isdir(card):
                return self._send(400, {'error': f'card not found: {card}'})
            fn = os.path.basename(j['file'])
            for old in os.listdir(card):   # one package per slot on the card
                if old.endswith('.wpk') and old.split('_')[0] == fn.split('_')[0] and old != fn:
                    os.remove(os.path.join(card, old))
            shutil.copy(j['file'], os.path.join(card, fn))
            try:
                os.sync()
            except Exception:  # noqa
                pass
            return self._send(200, {'ok': True, 'path': os.path.join(card, fn)})
        if p == '/api/send':
            dev = d.get('url', '').rstrip('/')
            if not dev.startswith('http'):
                dev = 'http://' + dev
            fn = os.path.basename(j['file'])
            try:
                r = urllib.request.urlopen(urllib.request.Request(f'{dev}/api/upload?name={fn}', data=open(j['file'], 'rb').read(), method='POST'), timeout=120)
                m = json.loads(r.read().decode())
                if m.get('error'):
                    return self._send(400, {'error': m['error']})
                s = json.loads(urllib.request.urlopen(urllib.request.Request(f"{dev}/api/models/{m['id']}/start", method='POST'), timeout=60).read().decode())
                frames = None
                if not s.get('error'):      # not done until the camera has processed frames (SDK Manager: 'waiting for target boot-up')
                    end = time.time() + 20
                    while time.time() < end and frames is None:
                        for mm in json.loads(urllib.request.urlopen(f'{dev}/api/models', timeout=5).read().decode()):
                            if mm['id'] == m['id'] and mm['stats']['frames'] > 0: frames = mm['stats']
                        if frames is None: time.sleep(1)
                return self._send(200, {'ok': True, 'id': m['id'], 'state': s.get('state'), 'error': s.get('error'), 'live': f'{dev}/#live', 'frames': frames})
            except Exception as e:  # noqa
                return self._send(400, {'error': f'cannot reach the camera: {getattr(e, "reason", e)}'})
        self._send(404, {'error': 'not found'})


def main():
    global OUT, LICENSE, EVAL_ARG
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--port', type=int, default=8095); ap.add_argument('--out', default=OUT)
    ap.add_argument('--calib', default=os.environ.get('WSDK_CALIB'), help='folder of .jpg for INT8 calibration (field photos)')
    ap.add_argument('--eval', default=os.environ.get('WSDK_EVAL'), help='folder of .jpg for the accuracy verdict')
    ap.add_argument('--license', default=os.environ.get('WSDK_LICENSE'), help='file with "<customer_id> <sign_key>"')
    ap.add_argument('--no-browser', action='store_true')
    a = ap.parse_args()
    OUT = os.path.abspath(os.path.expanduser(a.out)); cs.CALIB = a.calib; EVAL_ARG = a.eval
    cs.EVAL_IMAGES = a.eval or a.calib      # a verdict always: without --eval, judge on 20 of the calibration images
    if not a.eval: cs.EVAL_LIMIT = 20
    from .support import load_license
    LICENSE = load_license(a.license)
    os.makedirs(cs.JOBS_DIR, exist_ok=True)
    url = f'http://127.0.0.1:{a.port}/'
    print(f'Wisecon Edge AI Imager v{__version__}: {url}  out={OUT}  calib={a.calib or "-"}  signed={bool(LICENSE)}', flush=True)
    if not a.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    ThreadingHTTPServer(('127.0.0.1', a.port), H).serve_forever()


if __name__ == '__main__':
    main()
