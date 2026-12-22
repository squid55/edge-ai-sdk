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
import re, sys, argparse
import collections
import secrets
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

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, 'web')
FEEDBACK_DIR = os.environ.get('WSDK_FEEDBACK_DIR', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'feedback', 'inbox'))


TOOLCHAINS = {}    # target -> Toolchain instance
CALIB = None
API_KEYS = {}      # api key -> {'customer': id, 'sign_key': secret}; empty = open service (dev)
EVAL_IMAGES = None
EVAL_LIMIT = 200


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


class CompileError(Exception):
    """Fixed-shape failure: what / why / fix / doc. The user can act on it without a forum."""
    def __init__(self, what, why, fix, doc='docs/SPEC-wpk.md', code=400):
        super().__init__(f'{what}: {why} -> {fix}')
        self.body = {'what': what, 'why': why, 'fix': fix, 'doc': doc}; self.code = code


def preflight(onnx_bytes, cfg, target, labels=None):
    """Seconds, before the queue: opset, inputs, static shape, HxW vs cfg. Returns facts for the job page."""
    import onnx
    if onnx_bytes[:2] == b'PK' or onnx_bytes[:1] == b'\x80':
        raise CompileError('this is a PyTorch .pt file', 'Only ONNX is accepted here (a .pt file runs code when it is opened)',
                           'Give the .pt to wisecon make or wisecon imager on your PC and it is exported for you. By hand: yolo export model=best.pt format=onnx imgsz=384,640 opset=13')
    try:
        m = onnx.load_from_string(onnx_bytes)
    except Exception as e:  # noqa
        raise CompileError('cannot parse ONNX', str(e)[:200],
                           'Export again with torch.onnx.export or ultralytics export(format=onnx)')
    opset = max((o.version for o in m.opset_import if o.domain in ('', 'ai.onnx')), default=0)
    if opset < 11:
        raise CompileError('opset too old', f'opset {opset}; quantisation needs 11 or newer',
                           'Export with opset=13', 'https://onnxruntime.ai/docs/performance/model-optimizations/quantization.html')
    init = {i.name for i in m.graph.initializer}
    inputs = [i for i in m.graph.input if i.name not in init]
    if len(inputs) != 1:
        raise CompileError('model must have exactly one input', f'{len(inputs)} inputs: {[i.name for i in inputs]}',
                           'Keep one image tensor as the only input')
    dims = [d.dim_value if d.dim_value else (d.dim_param or '?') for d in inputs[0].type.tensor_type.shape.dim]
    if len(dims) != 4:
        raise CompileError('input must be NCHW', f'shape {dims}', 'Export with the shape [1,3,H,W]')
    n, c, h, w = dims
    if not isinstance(h, int) or not isinstance(w, int):
        raise CompileError('dynamic input size', f'shape {dims}',
                           f'Export with a fixed size: imgsz=({cfg["HEIGHT"]},{cfg["WIDTH"]}), dynamic=False')
    if (h, w) != (int(cfg['HEIGHT']), int(cfg['WIDTH'])):
        raise CompileError('settings size differs from the model input', f'model {w}x{h}, settings file {cfg["WIDTH"]}x{cfg["HEIGHT"]}',
                           f'Leave --cfg out and the settings follow the model. Or set WIDTH={w} HEIGHT={h} in your file, or export the model again')
    ops = collections.Counter(nd.op_type for nd in m.graph.node)
    # class count: YOLOv5u/v8/11 head is [1, 4+nc, N]; anything we can read is compared with labels.txt
    nc = None
    if m.graph.output:
        od = [d.dim_value for d in m.graph.output[0].type.tensor_type.shape.dim]
        if len(od) == 3 and od[1] > 4 and od[2] > od[1]:
            nc = od[1] - 4
        elif len(od) == 3 and od[2] > 4 and od[1] > od[2]:      # [1, N, 4+nc] layout (v5 legacy has +1 obj)
            nc = od[2] - 4
    if nc is not None and labels is not None and nc != len(labels):
        raise CompileError('class names do not match the model', f'labels.txt has {len(labels)} lines, the model has {nc} classes',
                           'Write labels.txt again in the order of names in the data.yaml used for training, one per line. Or leave --labels out if the model carries its names')
    return {'opset': opset, 'input': {'name': inputs[0].name, 'shape': dims}, 'nodes': sum(ops.values()), 'classes': nc,
            'op_types': dict(ops.most_common()), 'outputs': [o.name for o in m.graph.output], 'ir_version': m.ir_version}


# Why an op is left in FP32 by the ONNX INT8 policy. Said in the report, never silently.
FP32_REASON = {
    'Concat': 'coordinates (0..640) and scores (0..1) share one tensor; quantising it zeroes the scores',
    'Reshape': 'layout only', 'Transpose': 'layout only',
    'Resize': 'keeps box geometry exact', 'Split': 'layout only',
    'Sigmoid': 'score activation', 'Softmax': 'score activation',
    'Mul': 'decode arithmetic', 'Add': 'decode arithmetic', 'Sub': 'decode arithmetic',
    'Div': 'decode arithmetic', 'MaxPool': 'little gain from quantising', 'Slice': 'layout only',
}


def op_summary(model_path, facts, quantized):
    """Per-op-type table with precision and a reason column (Coral --show_operations + Xcode compute units)."""
    rows = []
    for op, n in facts['op_types'].items():
        if op in ('Conv', 'MatMul', 'Gemm') and quantized:
            rows.append({'op': op, 'count': n, 'precision': 'INT8', 'reason': 'main NPU operation'})
        elif op in ('Conv', 'MatMul', 'Gemm'):
            rows.append({'op': op, 'count': n, 'precision': 'FP32', 'reason': 'quantisation not requested'})
        else:
            rows.append({'op': op, 'count': n, 'precision': 'FP32', 'reason': FP32_REASON.get(op, 'kept FP32 by policy')})
    rows.sort(key=lambda r: (r['precision'] != 'FP32', -r['count']))   # FP32 (fallbacks) first, like a CPU-fallback list
    n8 = sum(r['count'] for r in rows if r['precision'] == 'INT8')
    return {'rows': rows, 'int8': n8, 'fp32': facts['nodes'] - n8, 'total': facts['nodes']}


def verdict(info):
    r = info.get('report')
    if info.get('fallback'):
        return {'level': 'WARN', 'reason': 'built as FP32: ' + info['fallback']}
    if not r and info.get('device_model'):
        return {'level': 'NOEVAL', 'reason': f"not verified on this PC: a model converted for {info['device_model']} runs only on that camera"}
    if not r:
        return {'level': 'NOEVAL', 'reason': 'not verified (no verification images)'}
    if r['match_rate'] is None:
        return {'level': 'FAIL', 'reason': 'the original model found nothing in the verification images (check the images or the settings)'}
    if r['match_rate'] >= 0.9 and (r['mean_iou'] or 0) >= 0.9:
        return {'level': 'PASS', 'reason': f"box match {r['match_rate']:.0%}, IoU {r['mean_iou']:.2f}"}
    if r['match_rate'] >= 0.75:
        return {'level': 'WARN', 'reason': f"box match {r['match_rate']:.0%}: add more calibration images from the site"}
    return {'level': 'FAIL', 'reason': f"box match {r['match_rate']:.0%}: this model does not survive INT8. Build it as FP32"}


def compile_request(fields, files, out_path, customer=None, job=None, progress=None):
    say = progress or (lambda stage, **kw: None)
    tc = toolchain_for(fields.get('target', 'pc'))
    name = fields.get('name', 'Model')
    index = int(fields.get('index', '1')); version = int(fields.get('version', '1'))
    quantize = fields.get('quantize', '0') == '1'
    do_eval = fields.get('eval', '1') == '1'   # default on: a package without a verdict is the silent-fallback anti-pattern
    cfg_text = files['cfg'].decode()
    cfg = pkg.parse_cfg(cfg_text)
    # the same rules for every front end (terminal, Imager, service): the camera refuses anything else
    if not re.fullmatch(r'[A-Za-z0-9]{1,32}', name):
        raise CompileError('bad name', f'"{name}": letters and digits only, up to 32 (it becomes part of the file name)', 'Use a name like HardHat or Vest2')
    if not (0 <= int(fields.get('index', '1')) <= 999) or int(fields.get('version', '1')) < 1:
        raise CompileError('slot or version out of range', f"slot {fields.get('index')}, version {fields.get('version')}", 'Slot 0 to 999, version 1 or more')
    labels = [l.strip() for l in files['labels'].decode().splitlines() if l.strip()]
    if not labels:
        raise CompileError('labels.txt is empty', 'It has no class name in it', 'One class per line, in the order of names in the training data.yaml')
    if files.get('prepost') or files.get('prepost_pc'):       # the vendor's own pre/post-processing library, in two builds
        from . import prepost
        if cfg.get('OPERATION', '').upper() != 'CUSTOM':
            raise CompileError('settings do not ask for your own library', f"OPERATION={cfg.get('OPERATION')} in the settings file, and a pre/post-processing library was given",
                               'Set OPERATION=CUSTOM in the settings file (--cfg), or leave the library out to use the built-in decoder', 'docs/PREPOST.md')
        with tempfile.TemporaryDirectory() as chk:
            paths = {}
            for key, fn in (('prepost', prepost.CAMERA_FILE), ('prepost_pc', prepost.PC_FILE)):
                if files.get(key):
                    paths[key] = os.path.join(chk, fn); open(paths[key], 'wb').write(files[key])
            try:
                prepost.check_files(tc.target, paths.get('prepost'), paths.get('prepost_pc'))
            except prepost.PrepostError as e:
                what, _, fix = str(e).partition('. ')
                raise CompileError('pre/post-processing library not usable', what, fix or 'See docs/PREPOST.md', 'docs/PREPOST.md')
    elif cfg.get('OPERATION', '').upper() == 'CUSTOM' and not files.get('postproc'):
        raise CompileError('no pre/post-processing library', 'The settings file says OPERATION=CUSTOM, and no library was given',
                           'Pass your library with --prepost-pc (and --prepost for a camera). examples/prepost_yolov8 is a starting point', 'docs/PREPOST.md')
    say('preflight')
    facts = preflight(files['onnx'], cfg, tc.target, labels)
    say('preflight.done', facts=facts, labels=len(labels))
    if job is not None:
        job['preflight'] = facts; job['labels'] = len(labels)
    with tempfile.TemporaryDirectory() as td:
        onnx_path = os.path.join(td, 'in.onnx')
        open(onnx_path, 'wb').write(files['onnx'])
        # camera converters get the head split into boxes and scores (their own models are built that way); on the PC it is opt-in
        want_split = fields.get('split', '1' if tc.name != 'onnx' else '0') == '1' and cfg.get('OPERATION', 'YOLO').upper() == 'YOLO'
        split_info = split_note = None
        if want_split:
            from .split import split_head
            sb, split_info = split_head(files['onnx'])
            if sb is None:
                split_note, split_info = f'head not split into boxes and scores: {split_info}', None
            else:
                open(onnx_path, 'wb').write(sb)
        say('compile', quantize=quantize, target=tc.target)
        try:
            model_path, info = tc.compile_onnx(onnx_path, cfg, td, quantize)
        except NotImplementedError as e:
            raise CompileError('no converter for this camera on this PC', str(e)[:200],
                               f'This build of the SDK cannot convert for {tc.target} yet. Use --target pc to try the model on the simulator', 'docs/ARCHITECTURE.md')
        except Exception as e:  # noqa
            raise CompileError('conversion failed', str(e)[:300],
                               'Check that the model uses opset 13, a fixed input and standard operations. If it happens again, report it with this record', 'docs/API.md')
        if split_info: info['outputs'] = {'layout': 'split', **split_info}
        if split_note: info.setdefault('warnings', []).append(split_note)
        open(onnx_path, 'wb').write(files['onnx'])          # the verdict always compares against the model as it was given
        if quantize and not info.get('quantized'):
            info['fallback'] = '; '.join(info.get('warnings') or ['no calibration images'])
        if tc.name == 'onnx':
            info['ops'] = op_summary(model_path, facts, bool(info.get('quantized')))
        else:                                   # a vendor converter decides the placement itself; the ONNX table would be a guess
            info['device_model'] = tc.target
            info.pop('cmd', None)               # the command line holds local paths: it stays in the log, not in the package
        if info.get('log') and job is not None:
            os.makedirs(JOBS_DIR, exist_ok=True); shutil.copy(info['log'], os.path.join(JOBS_DIR, job['id'] + '.log')); info['log'] = job['id'] + '.log'
        say('compile.done', info=info)
        info['opset'] = facts['opset']; info['input'] = facts['input']
        if job is not None:
            info['job'] = job['id']
        pp = None
        if files.get('postproc'):
            pp = os.path.join(td, 'postproc.py'); open(pp, 'wb').write(files['postproc'])
        lib_cam = lib_pc = None
        if files.get('prepost'):
            lib_cam = os.path.join(td, 'prepost.so'); open(lib_cam, 'wb').write(files['prepost'])
        if files.get('prepost_pc'):
            lib_pc = os.path.join(td, 'prepost.pc.so'); open(lib_pc, 'wb').write(files['prepost_pc'])
        if do_eval and EVAL_IMAGES and tc.name == 'onnx':   # device blobs are evaluated on the board, not here
            from .eval import evaluate
            say('eval', images=EVAL_IMAGES)
            ed = os.path.join(td, 'evalpkg'); os.makedirs(ed)
            open(os.path.join(ed, 'model.cfg'), 'w').write(cfg_text)
            open(os.path.join(ed, 'labels.txt'), 'w').write('\n'.join(labels) + '\n')
            json.dump({'name': name, 'files': {os.path.basename(model_path): {}}}, open(os.path.join(ed, 'manifest.json'), 'w'))
            shutil.copy(model_path, os.path.join(ed, os.path.basename(model_path)))
            if pp:
                shutil.copy(pp, os.path.join(ed, 'postproc.py'))
            if lib_pc:
                shutil.copy(lib_pc, os.path.join(ed, 'prepost.pc.so'))
            info['report'] = evaluate(onnx_path, ed, EVAL_IMAGES, EVAL_LIMIT)
        info['verdict'] = verdict(info)
        say('eval.done', verdict=info['verdict'], report=info.get('report'))
        say('sign', signed=bool(customer))
        extra = {'compile': info}
        if customer:
            extra['customer'] = customer['customer']
        manifest = pkg.build(out_path, model_path, cfg_text, labels, name, version, index,
                             backend=tc.name, postproc_path=pp, extra=extra,
                             target=tc.target, sign_key=customer and customer['sign_key'],
                             key_id=customer and customer['customer'] or 'default',
                             prepost_path=lib_cam, prepost_pc_path=lib_pc,
                             protect=fields.get('protect', '0') == '1')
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


# Job records: next to the checkout when developing, otherwise ~/.wisecon/jobs (an installed package or the single
# executable must not write into site-packages or PyInstaller's temporary folder, which vanishes at exit).
_CHECKOUT = os.path.isdir(os.path.join(os.path.dirname(HERE), 'tests')) and not getattr(sys, 'frozen', False)
JOBS_DIR = os.environ.get('WSDK_JOBS_DIR', os.path.join(os.path.dirname(HERE), 'jobs') if _CHECKOUT else os.path.expanduser('~/.wisecon/jobs'))


def job_save(job):
    os.makedirs(JOBS_DIR, exist_ok=True)
    json.dump(job, open(os.path.join(JOBS_DIR, job['id'] + '.json'), 'w'), ensure_ascii=False, indent=1)


def job_load(jid):
    fn = os.path.join(JOBS_DIR, os.path.basename(jid) + '.json')
    return json.load(open(fn)) if os.path.exists(fn) else None


def job_page(job):
    """Immutable job page (Qualcomm AI Hub pattern): verdict banner, accuracy before latency, ops table, failure in fixed shape."""
    tpl = open(os.path.join(WEB, 'job.html'), encoding='utf-8').read()
    return tpl.replace('__JOB__', json.dumps(job, ensure_ascii=False).replace('</', '<\\/'))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *a):
        print('[compile]', fmt % a)

    def _send(self, code, body, ctype='application/json'):
        self.send_response(code); self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        if self.path in ('/pico.min.css', '/wisecam.css', '/logo.jpg'):
            return self._send(200, open(os.path.join(WEB, self.path[1:]), 'rb').read(), 'image/jpeg' if self.path.endswith('.jpg') else 'text/css')
        if self.path.startswith('/jobs/'):
            jid = self.path[6:]
            if jid.endswith('.json'):
                j = job_load(jid[:-5]); return self._send(200 if j else 404, json.dumps(j or {'error': 'no such job'}, ensure_ascii=False).encode())
            j = job_load(jid)
            if not j:
                return self._send(404, b'no such job', 'text/plain')
            return self._send(200, job_page(j).encode(), 'text/html; charset=utf-8')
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

    def abs_url(self, path):
        host = self.headers.get('Host') or f'localhost:{self.server.server_port}'
        return f'http://{host}{path}'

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
                return self._send(401, json.dumps({'error': {'what': 'unauthorised', 'why': 'X-Api-Key is missing or wrong',
                                                             'fix': 'Send your key in the X-Api-Key header', 'doc': 'docs/API.md'}}).encode())
        job = {'id': secrets.token_hex(6), 'ts': time.strftime('%Y-%m-%dT%H:%M:%S'), 'status': 'running',
               'customer': customer and customer['customer'], 'service_version': __version__}
        t0 = time.time()
        try:
            fields, files = parse_multipart(self.headers, body)
            job['request'] = {k: v for k, v in fields.items()}; job['files'] = {k: len(v) for k, v in files.items()}
            for k in ('onnx', 'cfg', 'labels'):
                if k not in files:
                    raise CompileError(f'missing file field: {k}', 'The request needs three files: onnx, cfg, labels',
                                       f'Add -F {k}=@<file>', 'docs/API.md')
            cfg = pkg.parse_cfg(files['cfg'].decode())
            for k in ('WIDTH', 'HEIGHT', 'OPERATION'):
                if k not in cfg:
                    raise CompileError(f'settings file has no {k}', 'OPERATION, WIDTH and HEIGHT are required', f'Add a line {k}=...', 'docs/SPEC-wpk.md')
            name = fields.get('name', 'Model')
            fn = pkg.package_name(int(fields.get('index', '1')), fields.get('name', 'Model'),
                                  int(fields.get('version', '1')), int(cfg['WIDTH']), int(cfg['HEIGHT']))
            job['package'] = fn
            with tempfile.TemporaryDirectory() as td:
                out = os.path.join(td, fn)
                manifest = compile_request(fields, files, out, customer, job)
                data = open(out, 'rb').read()
            job.update(status='done', manifest=manifest, seconds=round(time.time() - t0, 1), size=len(data)); job_save(job)
            print(f"[job {job['id']}] {fn} {manifest['compile'].get('verdict', {}).get('level')} {job['seconds']}s")
            self.send_response(200); self.send_header('Content-Type', 'application/gzip')
            self.send_header('Content-Disposition', f'attachment; filename="{fn}"')
            self.send_header('X-Manifest', json.dumps(manifest)); self.send_header('X-Job-Id', job['id'])
            self.send_header('X-Job-Url', self.abs_url(f"/jobs/{job['id']}")); self.send_header('Content-Length', str(len(data)))
            self.end_headers(); self.wfile.write(data)
        except CompileError as e:
            job.update(status='failed', error=e.body, seconds=round(time.time() - t0, 1)); job_save(job)
            print(f"[job {job['id']}] FAILED {e.body['what']}")
            self._send(e.code, json.dumps({'error': dict(e.body, job=job['id'], job_url=self.abs_url(f"/jobs/{job['id']}"))}, ensure_ascii=False).encode())
        except Exception as e:  # noqa
            body = {'what': 'internal error', 'why': str(e)[:300], 'fix': 'Report it with this record. It is not caused by your input', 'doc': 'docs/OPERATIONS.md'}
            job.update(status='failed', error=body, seconds=round(time.time() - t0, 1)); job_save(job)
            self._send(500, json.dumps({'error': dict(body, job=job['id'], job_url=f"/jobs/{job['id']}")}, ensure_ascii=False).encode())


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
