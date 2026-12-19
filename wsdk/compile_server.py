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
        raise CompileError('PyTorch(.pt) 파일입니다 / this is a .pt file', '여기는 ONNX만 받습니다 (.pt는 열 때 코드가 실행되는 형식)',
                           'PC의 wisecon make 또는 wisecon imager에 .pt를 그대로 주면 자동으로 내보냅니다. 직접: yolo export model=best.pt format=onnx imgsz=384,640 opset=13')
    try:
        m = onnx.load_from_string(onnx_bytes)
    except Exception as e:  # noqa
        raise CompileError('ONNX 파일을 읽지 못함 / cannot parse ONNX', str(e)[:200],
                           'torch.onnx.export 또는 ultralytics export(format=onnx)로 다시 내보내세요')
    opset = max((o.version for o in m.opset_import if o.domain in ('', 'ai.onnx')), default=0)
    if opset < 11:
        raise CompileError('opset 너무 낮음 / opset too old', f'opset {opset}; 양자화 도구는 11 이상 필요',
                           'export 시 opset=13 지정', 'https://onnxruntime.ai/docs/performance/model-optimizations/quantization.html')
    init = {i.name for i in m.graph.initializer}
    inputs = [i for i in m.graph.input if i.name not in init]
    if len(inputs) != 1:
        raise CompileError('입력이 1개가 아님 / model must have exactly one input', f'{len(inputs)}개: {[i.name for i in inputs]}',
                           '이미지 텐서 하나만 입력으로 남기세요')
    dims = [d.dim_value if d.dim_value else (d.dim_param or '?') for d in inputs[0].type.tensor_type.shape.dim]
    if len(dims) != 4:
        raise CompileError('입력 차원이 4가 아님 / input must be NCHW', f'shape {dims}', '[1,3,H,W] 형태로 내보내세요')
    n, c, h, w = dims
    if not isinstance(h, int) or not isinstance(w, int):
        raise CompileError('입력 크기가 동적 / dynamic input size', f'shape {dims}',
                           f'export 시 imgsz=({cfg["HEIGHT"]},{cfg["WIDTH"]})로 고정하세요 (dynamic=False)')
    if (h, w) != (int(cfg['HEIGHT']), int(cfg['WIDTH'])):
        raise CompileError('cfg와 입력 크기 불일치 / cfg size != model input', f'model {w}x{h}, cfg {cfg["WIDTH"]}x{cfg["HEIGHT"]}',
                           f'--cfg를 빼면 모델 크기에 맞춰집니다. 또는 cfg의 WIDTH={w} HEIGHT={h}로 맞추거나 모델을 다시 내보내세요')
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
        raise CompileError('라벨 수와 모델 클래스 수가 다름 / labels != model classes', f'labels.txt {len(labels)}줄, 모델 출력은 {nc}클래스',
                           '학습에 쓴 data.yaml의 names 순서대로 labels.txt를 다시 만드세요 (한 줄에 하나)')
    return {'opset': opset, 'input': {'name': inputs[0].name, 'shape': dims}, 'nodes': sum(ops.values()), 'classes': nc,
            'op_types': dict(ops.most_common()), 'outputs': [o.name for o in m.graph.output], 'ir_version': m.ir_version}


# Why an op is left in FP32 by the ONNX INT8 policy. Said in the report, never silently.
FP32_REASON = {
    'Concat': '좌표(0..640)와 점수(0..1)가 한 텐서에 섞여 양자화하면 점수가 0이 됨 / mixed-range head tensor',
    'Reshape': '레이아웃 연산, 계산 없음 / layout only', 'Transpose': '레이아웃 연산 / layout only',
    'Resize': '업샘플 보간은 FP32 유지 / keeps box geometry exact', 'Split': '레이아웃 연산 / layout only',
    'Sigmoid': '점수 활성화, 범위 보존 / score activation', 'Softmax': '점수 활성화 / score activation',
    'Mul': '디코드 산술 / decode arithmetic', 'Add': '디코드 산술 / decode arithmetic', 'Sub': '디코드 산술 / decode arithmetic',
    'Div': '디코드 산술 / decode arithmetic', 'MaxPool': '풀링은 양자화 이득 적음 / little gain', 'Slice': '레이아웃 연산 / layout only',
}


def op_summary(model_path, facts, quantized):
    """Per-op-type table with precision and a reason column (Coral --show_operations + Xcode compute units)."""
    rows = []
    for op, n in facts['op_types'].items():
        if op in ('Conv', 'MatMul', 'Gemm') and quantized:
            rows.append({'op': op, 'count': n, 'precision': 'INT8', 'reason': 'NPU 주력 연산 / main NPU op'})
        elif op in ('Conv', 'MatMul', 'Gemm'):
            rows.append({'op': op, 'count': n, 'precision': 'FP32', 'reason': 'quantize=0 요청 / not requested'})
        else:
            rows.append({'op': op, 'count': n, 'precision': 'FP32', 'reason': FP32_REASON.get(op, '정책상 FP32 유지 / kept FP32 by policy')})
    rows.sort(key=lambda r: (r['precision'] != 'FP32', -r['count']))   # FP32 (fallbacks) first, like a CPU-fallback list
    n8 = sum(r['count'] for r in rows if r['precision'] == 'INT8')
    return {'rows': rows, 'int8': n8, 'fp32': facts['nodes'] - n8, 'total': facts['nodes']}


def verdict(info):
    r = info.get('report')
    if info.get('fallback'):
        return {'level': 'WARN', 'reason': 'FP32로 냈습니다: ' + info['fallback']}
    if not r:
        return {'level': 'NOEVAL', 'reason': '판정 생략 (판정 이미지 없음)'}
    if r['match_rate'] is None:
        return {'level': 'FAIL', 'reason': '기준 모델이 판정 이미지에서 아무것도 찾지 못했습니다 (이미지나 cfg를 확인)'}
    if r['match_rate'] >= 0.9 and (r['mean_iou'] or 0) >= 0.9:
        return {'level': 'PASS', 'reason': f"박스 일치율 {r['match_rate']:.0%}, IoU {r['mean_iou']:.2f}"}
    if r['match_rate'] >= 0.75:
        return {'level': 'WARN', 'reason': f"박스 일치율 {r['match_rate']:.0%}: 보정 이미지를 현장 사진으로 늘리세요"}
    return {'level': 'FAIL', 'reason': f"박스 일치율 {r['match_rate']:.0%}: INT8에 민감한 모델입니다. FP32로 다시 만드세요"}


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
        raise CompileError('모델 이름 규칙 위반 / bad name', f'"{name}": 영문·숫자만, 32자 이내 (파일 이름과 장치 슬롯에 쓰임)', 'name=MyModel 처럼 지정')
    if not (0 <= int(fields.get('index', '1')) <= 999) or int(fields.get('version', '1')) < 1:
        raise CompileError('index/version 범위 밖 / out of range', f"index {fields.get('index')}, version {fields.get('version')}", 'index 0~999, version 1 이상')
    labels = [l.strip() for l in files['labels'].decode().splitlines() if l.strip()]
    if not labels:
        raise CompileError('labels.txt가 비어 있음 / labels empty', '클래스 이름이 한 줄도 없음', '한 줄에 클래스 하나, 학습 data.yaml의 names 순서대로')
    say('preflight')
    facts = preflight(files['onnx'], cfg, tc.target, labels)
    say('preflight.done', facts=facts, labels=len(labels))
    if job is not None:
        job['preflight'] = facts; job['labels'] = len(labels)
    with tempfile.TemporaryDirectory() as td:
        onnx_path = os.path.join(td, 'in.onnx')
        open(onnx_path, 'wb').write(files['onnx'])
        say('compile', quantize=quantize, target=tc.target)
        try:
            model_path, info = tc.compile_onnx(onnx_path, cfg, td, quantize)
        except NotImplementedError as e:
            raise CompileError('이 대상의 툴체인이 설정되지 않음 / toolchain not configured', str(e)[:200],
                               f'서비스 호스트에 WSDK_TC_{tc.target.upper()} 환경변수로 벤더 컴파일러 경로를 지정', 'docs/ARCHITECTURE.md')
        except Exception as e:  # noqa
            raise CompileError('컴파일 실패 / compile failed', str(e)[:300],
                               'opset 13, 정적 입력, 표준 연산만 사용하는지 확인. 재현되면 이 잡 ID와 함께 신고', 'docs/API.md')
        if quantize and not info.get('quantized'):
            info['fallback'] = '; '.join(info.get('warnings') or ['no calibration images'])
        info['ops'] = op_summary(model_path, facts, bool(info.get('quantized')) and tc.name == 'onnx')
        if info.get('log') and job is not None:
            os.makedirs(JOBS_DIR, exist_ok=True); shutil.copy(info['log'], os.path.join(JOBS_DIR, job['id'] + '.log')); info['log'] = job['id'] + '.log'
        say('compile.done', info=info)
        info['opset'] = facts['opset']; info['input'] = facts['input']
        if job is not None:
            info['job'] = job['id']
        pp = None
        if files.get('postproc'):
            pp = os.path.join(td, 'postproc.py'); open(pp, 'wb').write(files['postproc'])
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
        if self.path == '/pico.min.css':
            return self._send(200, open(os.path.join(WEB, 'pico.min.css'), 'rb').read(), 'text/css')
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
                return self._send(401, json.dumps({'error': {'what': '인증 실패 / unauthorised', 'why': 'X-Api-Key 없음 또는 불일치',
                                                             'fix': '발급받은 키를 X-Api-Key 헤더에 넣으세요', 'doc': 'docs/API.md'}}).encode())
        job = {'id': secrets.token_hex(6), 'ts': time.strftime('%Y-%m-%dT%H:%M:%S'), 'status': 'running',
               'customer': customer and customer['customer'], 'service_version': __version__}
        t0 = time.time()
        try:
            fields, files = parse_multipart(self.headers, body)
            job['request'] = {k: v for k, v in fields.items()}; job['files'] = {k: len(v) for k, v in files.items()}
            for k in ('onnx', 'cfg', 'labels'):
                if k not in files:
                    raise CompileError(f'파일 누락 / missing file field: {k}', '멀티파트에 onnx, cfg, labels 세 파일이 필요',
                                       f'-F {k}=@<file> 을 추가하세요', 'docs/API.md')
            cfg = pkg.parse_cfg(files['cfg'].decode())
            for k in ('WIDTH', 'HEIGHT', 'OPERATION'):
                if k not in cfg:
                    raise CompileError(f'cfg에 {k} 없음 / cfg missing {k}', 'model.cfg는 OPERATION, WIDTH, HEIGHT가 필수', f'{k}=... 줄을 추가', 'docs/SPEC-wpk.md')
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
            body = {'what': '서비스 내부 오류 / internal error', 'why': str(e)[:300], 'fix': '이 잡 ID로 신고하세요. 사용자 입력 문제가 아닙니다', 'doc': 'docs/OPERATIONS.md'}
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
