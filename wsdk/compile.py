"""wsdk make: from ONNX to a camera package, in the terminal.

    python -m wsdk.compile                       # no arguments: asks step by step, then shows the command it ran
    python -m wsdk.compile --onnx best.onnx --labels labels.txt --name Helmet --index 10
    python -m wsdk.compile --response-file last.json           # unattended, same answers as last time
    ... --server http://host:8090 --key K        # use a compile service instead of this PC
    ... --install http://camera:8080             # then install + start on a camera
    ... --sd /media/CARD                         # or copy to a memory card

By default the model is compiled on this PC; it never leaves the machine.
"""
import argparse, glob, itertools, json, os, re, shutil, sys, threading, time, urllib.request, urllib.error, uuid

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
DEFAULT_CFG = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'defaults', 'yolov8n_coco.cfg')
STATE_DIR = os.path.expanduser('~/.wisecon'); LAST = os.path.join(STATE_DIR, 'last.json')

# ---- terminal helpers (stdlib only; colour off when not a tty or NO_COLOR)
TTY = sys.stdout.isatty() and not os.environ.get('NO_COLOR')
def c(code, s): return f'\033[{code}m{s}\033[0m' if TTY else s
B = lambda s: c('1', s); DIM = lambda s: c('2', s); OK = lambda s: c('32', s); BAD = lambda s: c('31', s); WARN = lambda s: c('33', s); BLUE = lambda s: c('34', s)

class Step:
    """[2/4] 변환 (INT8) ⠋ ... -> ✓ 7.9s  detail"""
    def __init__(self, i, n, title):
        self.i, self.n, self.title, self.t0, self.stop = i, n, title, time.time(), False
        head = f'[{i}/{n}] ' if i is not None else '  '
        self.line = head + title + ' ' * max(1, 16 - width(title))
        if TTY:
            self.th = threading.Thread(target=self.spin, daemon=True); self.th.start()
    def spin(self):
        for ch in itertools.cycle('⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'):
            if self.stop: return
            sys.stdout.write(f'\r{self.line} {BLUE(ch)} {DIM(f"{time.time()-self.t0:4.1f}s")}'); sys.stdout.flush(); time.sleep(0.1)
    def done(self, detail='', ok=True):
        self.stop = True
        if TTY: self.th.join(); sys.stdout.write('\r\033[K')
        mark = OK('✓') if ok else BAD('✗')
        print(f'{self.line} {mark} {DIM(f"{time.time()-self.t0:4.1f}s")}  {detail}', flush=True)

def width(s):
    import unicodedata
    s = re.sub(r'\033\[[0-9;]*m', '', s)
    return sum(2 if unicodedata.east_asian_width(ch) in 'WF' else 1 for ch in s)

HOME = os.path.expanduser('~')
def short(p):
    """~ for the home folder, so paths fit the line."""
    p = str(p)
    return '~' + p[len(HOME):] if p.startswith(HOME + os.sep) else p

def human(nbytes):
    return f'{nbytes/1048576:.1f} MB' if nbytes >= 1048576 else f'{nbytes//1024} KB'

def section(i, n, title):
    print('\n' + B(f'{i}/{n} {title}'))

def ask_yn(q, default=True):
    while True:
        try: a = input(B('? ') + q + (' [Y/n]: ' if default else ' [y/N]: ')).strip().lower()
        except EOFError: a = ''
        if not a: return default
        if a in ('y', 'yes', '예', 'ㅇ'): return True
        if a in ('n', 'no', '아니오', 'ㄴ'): return False
        print(BAD('   y 또는 n'))

def box(title, lines, color=OK):
    w = min(max([width(title) + 2] + [width(l) for l in lines]) + 2, shutil.get_terminal_size((100, 20)).columns - 2)
    print(color('┌ ' + title + ' ' + '─' * max(0, w - width(title) - 2)))
    for l in lines: print(color('│ ') + l)
    print(color('└' + '─' * w))

def ask(q, default=None, choices=None, validate=None, files=None):
    """One question. choices: list of (value, label) shown numbered. files: glob pattern(s) offered as a numbered list."""
    while True:
        hint = ''
        if choices:
            for i, (v, lbl) in enumerate(choices, 1):
                print(f'   {i}) {lbl}' + (DIM('  (기본)') if v == default else ''))
        if files:
            found = sorted(set(itertools.chain.from_iterable(glob.glob(p) for p in files)))[:12]
            for i, f in enumerate(found, 1): print(f'   {i}) {f}')
            if found: hint = ' 번호 또는 경로'
        d = f' [{default}]' if default not in (None, '') else ''
        if choices and default in [v for v, _ in choices]:
            d = f' [{[v for v, _ in choices].index(default) + 1}]'
        try:
            a = input(B('? ') + q + hint + d + ': ').strip()
        except EOFError:
            a = ''
        if not a and default is not None: a = str(default)
        if choices:
            vals = [v for v, _ in choices]
            if a.isdigit() and 1 <= int(a) <= len(choices): a = vals[int(a) - 1]
            if a not in vals: print(BAD('   번호를 고르세요')); continue
        if files and a.isdigit() and found and 1 <= int(a) <= len(found): a = found[int(a) - 1]
        if validate:
            err = validate(a)
            if err: print(BAD('   ' + err)); continue
        return a

def interactive(a):
    from . import __version__
    from .toolchains import targets, TARGET_INFO
    from .discover import find
    from .support import load_license, install_license
    print(B(f'Wisecon Edge AI v{__version__} · 모델을 카메라 패키지로') + DIM('   Enter = 기본값 · Ctrl-C = 취소'))
    last = {}
    try: last = json.load(open(LAST))
    except Exception: pass

    section(1, 4, '모델')
    a.onnx = ask('모델 파일 (.onnx 또는 .pt)', a.onnx or last.get('onnx'), files=['*.onnx', '*.pt', '**/*.onnx', '**/*.pt', os.path.expanduser('~/Downloads/*.onnx'), os.path.expanduser('~/Downloads/*.pt')],
                 validate=lambda v: None if os.path.isfile(v) and v.endswith(('.onnx', '.pt')) else '파일이 없거나 .onnx/.pt가 아닙니다')
    from .ptexport import onnx_names
    has_names = a.onnx.endswith('.pt') or bool(onnx_names(open(a.onnx, 'rb').read()))
    if has_names:
        a.labels = ask('클래스 이름 파일 (Enter = 모델에 들어 있는 이름 사용)', a.labels or (last.get('labels') if last.get('onnx') == a.onnx else None),
                       validate=lambda v: None if not v or os.path.isfile(v) else '파일이 없습니다') or None
    else:
        a.labels = ask('클래스 이름 파일 (labels.txt, 한 줄에 하나)', a.labels or last.get('labels'), files=['*.txt', '**/labels*.txt'],
                       validate=lambda v: None if os.path.isfile(v) else '파일이 없습니다')
    a.name = ask('이름 (영문·숫자)', a.name or last.get('name') or os.path.splitext(os.path.basename(a.onnx))[0].title().replace('_', '')[:12],
                 validate=lambda v: None if v.isalnum() and len(v) <= 32 else '영문·숫자만, 32자 이내')
    a.index = int(ask('슬롯 번호 (0-999, 같은 번호면 교체)', a.index if a.index is not None else last.get('index', 10), validate=lambda v: None if str(v).isdigit() and int(v) <= 999 else '0~999'))

    section(2, 4, '카메라')
    st = Step(None, None, '카메라 찾기'); cams = find(1.5); a._cams = cams
    st.done(f'{len(cams)}대' if cams else DIM('없음 (같은 네트워크에 켜진 카메라가 없습니다)'))
    a._cam = None
    if cams:
        pick = ask('번호', cams[0]['url'], choices=[(c['url'], f"{c.get('host','')}  {c['url']}  v{c.get('version')}  {TARGET_INFO.get(c.get('target'), {}).get('label', c.get('target'))}"
                                                     + (DIM('  서명 필수') if c.get('requires_signature') else '')) for c in cams] + [('none', '카메라 없이 파일만 만들기')])
        if pick != 'none': a._cam = pick
    if a._cam:
        a.target = next(c.get('target') for c in cams if c['url'] == a._cam)
        print(DIM('  대상 장치: ') + TARGET_INFO.get(a.target, {}).get('label', a.target) + DIM('  (카메라에 맞춤)'))
    else:
        a.target = ask('대상 장치', a.target if a.target != 'pc' else last.get('target', 'pc'),
                       choices=[(t['target'], t['label'] + ('' if t['ready'] else DIM('  — 이 PC에 툴체인 없음'))) for t in targets()])
    lic = load_license(a.license)
    needs = bool(a._cam and next(c.get('requires_signature') for c in cams if c['url'] == a._cam))
    print(DIM('  라이선스: ') + (f"{lic['customer']}  {DIM(short(lic['path']))}" if lic else '없음 → 서명 없는 시험용 패키지' + DIM(' (개발용 카메라에서만 돕니다)')))
    if needs and not lic: print(WARN('  이 카메라는 서명된 패키지만 받습니다. 라이선스 파일을 넣으세요.'))
    lp = ask('라이선스 파일 (Enter = ' + ('그대로' if lic else '서명 없이') + ')', '', validate=lambda v: None if not v or os.path.isfile(v) else '파일이 없습니다')
    if lp:
        try:
            lic = install_license(open(lp).read()); print(OK('  ✓ ') + f"라이선스 저장: {lic['customer']} → {short(lic['path'])}")
        except ValueError as e:
            print(BAD('  ' + str(e)))
    a.license = lic and lic['path']

    section(3, 4, '옵션')
    a.no_quantize = not ask_yn('INT8 양자화 (카메라에서 빠름, 정확도 판정 포함)', True)
    if not a.no_quantize:
        a.calib = ask('보정 이미지 폴더 (현장 사진 .jpg, 없으면 Enter → FP32)', a.calib or last.get('calib') or '', validate=lambda v: None if not v or os.path.isdir(v) else '폴더가 없습니다') or None
        if a.calib:
            n = len([f for f in os.listdir(a.calib) if f.lower().endswith(('.jpg', '.jpeg', '.png'))])
            print(DIM(f'  {n}장') + (WARN('  — 50장 미만이면 정확도가 흔들립니다') if n < 50 else ''))
        else:
            a.no_quantize = True; print(DIM('  보정 이미지가 없어 FP32로 만듭니다'))
    a.eval = ask('정확도 판정 이미지 폴더' + (' (Enter = 보정 이미지 20장으로 판정)' if a.calib and not a.no_quantize else ' (없으면 Enter → 판정 생략)'),
                 a.eval or last.get('eval') or '', validate=lambda v: None if not v or os.path.isdir(v) else '폴더가 없습니다') or None

    section(4, 4, '만든 뒤')
    nxt = ask('번호', 'install' if a._cam else 'file', choices=[('install', '카메라로 보내서 실행'), ('file', '파일만 만들기'), ('sd', '메모리 카드에 복사')])
    if nxt == 'install':
        if a._cam: a.install = a._cam
        elif cams:
            a.install = ask('카메라', cams[0]['url'], choices=[(c['url'], f"{c.get('host','')}  {c['url']}") for c in cams] + [('manual', '직접 입력')])
            if a.install == 'manual': a.install = ask('카메라 주소', last.get('install') or 'http://192.168.10.105:8080')
        else:
            print(DIM('  같은 네트워크에서 카메라를 찾지 못했습니다 (UDP 18080). 주소를 직접 넣으세요.'))
            a.install = ask('카메라 주소', last.get('install') or 'http://192.168.10.105:8080')
    if nxt == 'sd': a.sd = ask('카드 폴더', last.get('sd') or '/media', validate=lambda v: None if os.path.isdir(v) else '폴더가 없습니다')
    print()
    return a

def command_line(a):
    from .support import tool_name
    parts = [tool_name(), f'--onnx {short(a.onnx)}'] + ([f'--labels {short(a.labels)}'] if a.labels else []) + [f'--name {a.name}', f'--index {a.index}']
    if a.target != 'pc': parts.append(f'--target {a.target}')
    if a.no_quantize: parts.append('--no-quantize')
    if a.calib: parts.append(f'--calib {short(a.calib)}')
    if a.eval and not getattr(a, '_eval_from_calib', False): parts.append(f'--eval {short(a.eval)}')
    if a.cfg != DEFAULT_CFG: parts.append(f'--cfg {a.cfg}')
    if a.server: parts.append(f'--server {a.server}')
    if a.install: parts.append(f'--install {a.install}')
    if a.sd: parts.append(f'--sd {a.sd}')
    return ' '.join(parts)

def save_last(a):
    os.makedirs(STATE_DIR, exist_ok=True)
    json.dump({k: getattr(a, k) for k in ('onnx', 'labels', 'name', 'index', 'target', 'no_quantize', 'calib', 'eval', 'cfg', 'server', 'install', 'sd')}, open(LAST, 'w'), ensure_ascii=False, indent=1)
    if a.export_response_file:
        from .support import write_response
        os.makedirs(os.path.dirname(os.path.abspath(a.export_response_file)), exist_ok=True)
        write_response(a.export_response_file, {'onnx': a.onnx, 'labels': a.labels, 'cfg': a.cfg if a.cfg != DEFAULT_CFG else None, 'name': a.name, 'index': a.index, 'version': a.version,
                                                 'target': a.target, 'quantize': '0' if a.no_quantize else '1', 'calib': a.calib, 'eval': a.eval, 'license': a.license,
                                                 'install': a.install, 'sd': a.sd, 'out': a.out})
        print(DIM('응답 파일 저장: ') + a.export_response_file)

# ---- compile: local (default) or through a service
def export_logs(a, job):
    if a.export_logs:
        from .support import bundle
        os.makedirs(a.export_logs, exist_ok=True); f = os.path.join(a.export_logs, f"support-{job['id']}.zip")
        open(f, 'wb').write(bundle(job)); print(DIM('지원용 로그 묶음: ') + f)


def compile_local(a, fields, files):
    from . import compile_server as cs, pkg
    cs.CALIB = a.calib; cs.EVAL_IMAGES = a.eval; cs.EVAL_LIMIT = 20 if getattr(a, '_eval_from_calib', False) else 200
    cs.TOOLCHAINS.clear()
    from .support import load_license
    lic = load_license(a.license); customer = lic and {'customer': lic['customer'], 'sign_key': lic['sign_key']}
    cfg = pkg.parse_cfg(files['cfg'].decode())
    fn = pkg.package_name(a.index, a.name, a.version, int(cfg['WIDTH']), int(cfg['HEIGHT']))
    os.makedirs(a.out, exist_ok=True); path = os.path.join(a.out, fn)
    os.makedirs(cs.JOBS_DIR, exist_ok=True)
    job = {'id': cs.secrets.token_hex(6), 'ts': time.strftime('%Y-%m-%dT%H:%M:%S'), 'status': 'running', 'request': fields, 'package': fn, 'local': True}
    n = 4; step = [None]
    def progress(stage, **kw):
        if stage == 'preflight': step[0] = Step(1, n, '검사')
        elif stage == 'preflight.done':
            f = kw['facts']; sh = f['input']['shape']; step[0].done(f"opset {f['opset']}, 입력 {sh[3]}×{sh[2]}, {kw['labels']} 클래스, 연산 {f['nodes']}개")
        elif stage == 'compile': step[0] = Step(2, n, '변환 INT8' if kw['quantize'] else '변환 FP32')
        elif stage == 'compile.done':
            i = kw['info']; o = i.get('ops') or {}
            step[0].done((f"Conv/MatMul {o.get('int8', 0)}개를 INT8로, {o.get('fp32', 0)}개는 FP32" if i.get('quantized') else '양자화 없이 그대로') + (WARN(f"  주의 {len(i['warnings'])}건") if i.get('warnings') else ''))
        elif stage == 'eval': step[0] = Step(3, n, '정확도 판정')
        elif stage == 'eval.done':
            v = kw['verdict']; r = kw.get('report') or {}
            if step[0] is None or step[0].i != 3: step[0] = Step(3, n, '정확도 판정')
            col = {'PASS': OK, 'WARN': WARN, 'FAIL': BAD}.get(v['level'], DIM)
            step[0].done(col(v['level']) + '  ' + v['reason'] + (f"  ({r.get('images')}장, PC {r.get('ref_ms')} → {r.get('test_ms')} ms)" if r.get('test_ms') else ''), ok=v['level'] != 'FAIL')
        elif stage == 'sign':
            s = Step(4, n, '패키지'); s.done('서명 ' + customer['customer'] if customer else '서명 없음 (시험용)')
    try:
        manifest = cs.compile_request(fields, files, path, customer, job, progress)
    except cs.CompileError as e:
        if step[0] and not step[0].stop: step[0].done(BAD(e.body['what']), ok=False)
        job.update(status='failed', error=e.body); cs.job_save(job); export_logs(a, job)
        box('실패: ' + e.body['what'], ['이유  ' + e.body['why'], '조치  ' + e.body['fix'], DIM(f"기록  {short(os.path.join(cs.JOBS_DIR, job['id'] + '.json'))}")], BAD); sys.exit(2)
    job.update(status='done', manifest=manifest, size=os.path.getsize(path)); cs.job_save(job)
    export_logs(a, job)
    return path, manifest, os.path.join(cs.JOBS_DIR, job['id'] + '.json')

def multipart(fields, files):
    b = uuid.uuid4().hex.encode(); out = []
    for k, v in fields.items():
        out += [b'--' + b, f'Content-Disposition: form-data; name="{k}"'.encode(), b'', str(v).encode()]
    for k, data in files.items():
        out += [b'--' + b, f'Content-Disposition: form-data; name="{k}"; filename="{k}"'.encode(), b'Content-Type: application/octet-stream', b'', data]
    out += [b'--' + b + b'--', b'']
    return b'\r\n'.join(out), b'multipart/form-data; boundary=' + b

def compile_remote(a, fields, files):
    if not a.key: sys.exit('서비스를 쓰려면 API 키가 필요합니다: --key 또는 WSDK_API_KEY')
    s = Step(1, 1, '서비스 컴파일')
    body, ctype = multipart(fields, files)
    req = urllib.request.Request(a.server.rstrip('/') + '/compile', data=body, method='POST', headers={'Content-Type': ctype.decode(), 'X-Api-Key': a.key})
    try:
        with urllib.request.urlopen(req, timeout=1800) as r: data = r.read(); h = r.headers
    except urllib.error.HTTPError as e:
        s.done(BAD('실패'), ok=False)
        try:
            err = json.loads(e.read().decode()).get('error', {})
            box('실패: ' + str(err.get('what')), ['이유: ' + str(err.get('why')), '조치: ' + str(err.get('fix')), DIM('잡 페이지: ' + str(err.get('job_url')))], BAD)
        except json.JSONDecodeError: print(BAD(f'HTTP {e.code}'))
        sys.exit(2)
    except urllib.error.URLError as e:
        s.done(BAD('연결 실패'), ok=False); sys.exit(f'서비스에 연결할 수 없음: {a.server} ({e.reason})')
    fn = h.get('Content-Disposition', '').split('filename="')[-1].rstrip('"')
    os.makedirs(a.out, exist_ok=True); path = os.path.join(a.out, fn); open(path, 'wb').write(data)
    man = json.loads(h.get('X-Manifest', '{}')); s.done(f"{fn}  잡 {h.get('X-Job-Url')}")
    return path, man, h.get('X-Job-Url')

def verify_on_camera(dev, mid, timeout=20):
    """Like SDK Manager's 'waiting for target boot-up': the job is not done until the camera has processed frames."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            for m in json.loads(urllib.request.urlopen(f'{dev}/api/models', timeout=5).read().decode()):
                if m['id'] == mid and m['state'] == 'running' and m['stats']['frames'] > 0:
                    return m
                if m['id'] == mid and m['state'] == 'error':
                    return None
        except Exception:  # noqa
            pass
        time.sleep(1)
    return None


def deliver(a, path):
    fn = os.path.basename(path)
    if a.install == 'auto':
        from .discover import find
        cams = find(1.5)
        if not cams: sys.exit('--install auto: 카메라를 찾지 못했습니다')
        if len(cams) > 1: print(WARN(f'카메라 {len(cams)}대 발견, 첫 번째로 보냅니다: ') + ', '.join(c['url'] for c in cams))
        a.install = cams[0]['url']
    if a.sd:
        if not os.path.isdir(a.sd): sys.exit(f'카드 폴더가 없음: {a.sd}')
        for old in os.listdir(a.sd):
            if old.endswith('.wpk') and old.split('_')[0] == fn.split('_')[0] and old != fn: os.remove(os.path.join(a.sd, old))
        shutil.copy(path, os.path.join(a.sd, fn))
        try: os.sync()
        except Exception: pass
        print(OK('  ✓ ') + f'카드에 복사됨: {os.path.join(a.sd, fn)}  — 카메라에 꽂으면 설치·실행되고 {fn[:-4]}.result.txt가 생깁니다')
    if a.install:
        dev = a.install.rstrip('/'); dev = dev if dev.startswith('http') else 'http://' + dev
        s = Step(1, 2, '카메라 설치')
        try:
            try:
                j = json.loads(urllib.request.urlopen(urllib.request.Request(f'{dev}/api/upload?name={fn}', data=open(path, 'rb').read(), method='POST'), timeout=120).read().decode())
            except urllib.error.HTTPError as e:      # the camera answers 4xx with {"error": ...}: that is the message, not a connection problem
                try: j = json.loads(e.read().decode())
                except Exception: j = {'error': f'HTTP {e.code}'}
            if j.get('error'):
                s.done(BAD(j['error']), ok=False)
                if 'not signed' in j['error']: print(BAD('이 카메라는 서명된 패키지만 받습니다. 라이선스 파일로 다시 만드세요: --license <파일> 또는 ~/.wisecon/license.txt'))
                sys.exit(3)
            st = json.loads(urllib.request.urlopen(urllib.request.Request(f"{dev}/api/models/{j['id']}/start", method='POST'), timeout=60).read().decode())
            s.done(f"{j['id']} " + ('실행 중' if st.get('state') == 'running' else str(st.get('state'))) + (BAD('  ' + st['error']) if st.get('error') else ''), ok=not st.get('error'))
            if not st.get('error'):
                v = Step(2, 2, '첫 프레임 확인')
                m = verify_on_camera(dev, j['id'])
                if m: v.done(f"카메라가 처리 중: {m['stats']['frames']} 프레임, 추론 {m['stats']['infer_ms']} ms"); return f'{dev}/#live'
                else: v.done(WARN('20초 안에 프레임이 처리되지 않음 — 카메라의 영상 입력을 확인하세요') + f"   {dev}/", ok=False)
        except urllib.error.URLError as e:
            s.done(BAD('연결 실패'), ok=False); sys.exit(f'카메라에 연결할 수 없음: {dev} ({getattr(e, "reason", e)})')

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--onnx', '--model', dest='onnx', help='.onnx, or an Ultralytics .pt'); ap.add_argument('--labels', help='optional when the model carries its class names'); ap.add_argument('--cfg', default=DEFAULT_CFG)
    ap.add_argument('--name'); ap.add_argument('--index', type=int); ap.add_argument('--version', type=int, default=1); ap.add_argument('--target', default='pc')
    ap.add_argument('--no-quantize', action='store_true'); ap.add_argument('--no-eval', action='store_true')
    ap.add_argument('--calib', default=os.environ.get('WSDK_CALIB')); ap.add_argument('--eval', default=os.environ.get('WSDK_EVAL'))
    ap.add_argument('--license', help='file "<customer_id> <sign_key>" to sign packages (default ~/.wisecon/license.txt or WSDK_LICENSE)')
    ap.add_argument('--server', default=os.environ.get('WSDK_SERVER'), help='compile service URL (default: compile on this PC)')
    ap.add_argument('--key', default=os.environ.get('WSDK_API_KEY'))
    ap.add_argument('--out', default='out'); ap.add_argument('--install', help='camera URL, or "auto" to pick the one found on the LAN'); ap.add_argument('--sd')
    ap.add_argument('--response-file', help='.ini or .json of answers (~/.wisecon/last.json is written after every run)')
    ap.add_argument('--export-response-file', help='write the answers of this run as an .ini for unattended re-runs')
    ap.add_argument('--export-logs', help='after the run, write a support bundle zip (job record + environment, no model) to this folder')
    ap.add_argument('--list-cameras', action='store_true', help='show cameras found on the LAN and exit')
    ap.add_argument('-i', '--interactive', action='store_true', help='ask step by step even if arguments are given')
    ap.add_argument('--print-command', action='store_true', help='show the equivalent command line and exit')
    a = ap.parse_args()
    if a.list_cameras:
        from .discover import find
        for cm in find(1.5): print(f"{cm['url']:28} {cm.get('host','')[:24]:24} v{cm.get('version')} {cm.get('target')} 모델 {cm.get('models')} 실행 {cm.get('running')}")
        return
    if a.response_file:
        from .support import read_response
        for k, v in read_response(a.response_file).items():
            if getattr(a, k, None) in (None, False, DEFAULT_CFG, 'pc') and v not in (None, ''): setattr(a, k, v)
    if a.interactive or not (a.onnx and a.name and a.index is not None):
        if not sys.stdin.isatty() and not a.interactive:
            ap.error('--onnx, --name, --index are required (or run in a terminal for prompts)')
        a = interactive(a)
    a.index = int(a.index)
    for what, f in (('모델 파일 (--onnx)', a.onnx), ('클래스 이름 파일 (--labels)', a.labels), ('설정 파일 (--cfg)', a.cfg)):
        if f and not os.path.isfile(f):
            box('실패: 파일이 없음 / file not found', [f'이유  {what}: {f}', f'조치  경로를 확인하세요. 지금 폴더는 {short(os.getcwd())}'], BAD); sys.exit(2)
    for what, d in (('보정 이미지 폴더 (--calib)', a.calib), ('판정 이미지 폴더 (--eval)', a.eval)):
        if d and not os.path.isdir(d):
            box('실패: 폴더가 없음 / folder not found', [f'이유  {what}: {d}', f'조치  경로를 확인하세요. 지금 폴더는 {short(os.getcwd())}'], BAD); sys.exit(2)
    if a.no_eval: a.eval = None
    elif not a.eval and a.calib and not a.no_quantize and not a.server:
        a.eval = a.calib; a._eval_from_calib = True     # a verdict always: judge on 20 of the calibration images
    save_last(a)
    if a.print_command: print(command_line(a)); return
    from . import compile_server as _cs
    from .ptexport import prepare, is_pt
    model_bytes = open(a.onnx, 'rb').read(); cfg_bytes = open(a.cfg, 'rb').read()
    st = Step(None, None, '.pt → ONNX') if is_pt(model_bytes) else None
    try:
        model_bytes, labels_bytes, prep = prepare(model_bytes, open(a.labels, 'rb').read() if a.labels else None, cfg_bytes.decode(), cfg_auto=(a.cfg == DEFAULT_CFG))
    except _cs.CompileError as e:
        if st: st.done(BAD(e.body['what']), ok=False)
        box('실패: ' + e.body['what'], ['이유  ' + e.body['why'], '조치  ' + e.body['fix']], BAD); sys.exit(2)
    if st: st.done(f"Ultralytics {prep.get('ultralytics')}로 내보냄")
    nl = len(prep['names'])
    if prep['labels_from'] == 'model': print(DIM('  클래스 이름      모델에서 읽음: ') + ', '.join(prep['names'][:6]) + (' …' if nl > 6 else ''))
    if prep['warning']: print(WARN('  주의  ') + prep['warning'])
    cfg_bytes = prep['cfg']
    if prep['cfg_fitted']: print(DIM('  설정             모델에 맞춤: ') + f"입력 {prep['cfg_fitted'][0]}×{prep['cfg_fitted'][1]}")
    if prep['cfg_note']: print(WARN('  주의  ') + prep['cfg_note'])
    print(DIM('요약  ') + f"{os.path.basename(a.onnx)} ({nl} 클래스) → {a.name}, 슬롯 {a.index} · {a.target} · "
          + ('FP32' if a.no_quantize else 'INT8' + (f" (보정 {len(os.listdir(a.calib))}장" + (', 판정 20장' if getattr(a, '_eval_from_calib', False) else '') + ')' if a.calib else ''))
          + (' · 판정 ' + short(a.eval) if a.eval and not getattr(a, '_eval_from_calib', False) else '')
          + (f' → {a.install}' if a.install else '') + (f' → 카드 {a.sd}' if a.sd else ''))
    files = {'onnx': model_bytes, 'cfg': cfg_bytes, 'labels': labels_bytes}
    fields = {'name': a.name, 'index': str(a.index), 'version': str(a.version), 'target': a.target, 'quantize': '0' if a.no_quantize else '1', 'eval': '0' if a.no_eval else '1'}
    t0 = time.time()
    path, man, record = compile_remote(a, fields, files) if a.server else compile_local(a, fields, files)
    comp = man.get('compile', {}); v = comp.get('verdict') or {}; r = comp.get('report') or {}
    lvl = v.get('level')
    lines = [B(short(os.path.abspath(path))) + DIM(f'  {human(os.path.getsize(path))}'),
             f"판정 {lvl} · {v.get('reason')}" if lvl != 'NOEVAL' else DIM('판정 없음 · 판정 이미지가 없었습니다 (--eval 폴더 또는 보정 이미지)'),
             ('INT8' if comp.get('quantized') else 'FP32') + (f" · PC에서 {r['test_ms']} ms (참고)" if r.get('test_ms') else '') + (f" · 서명 {man['signature']['key_id']}" if man.get('signature') else ' · 서명 없음 (시험용)')]
    lines += [WARN('주의 ' + w) for w in comp.get('warnings') or []]
    print()
    box({'PASS': '파일이 만들어졌습니다', 'WARN': '파일이 만들어졌습니다 · 확인 필요', 'FAIL': '만들어졌지만 쓰지 마세요', 'NOEVAL': '파일이 만들어졌습니다'}.get(lvl, '파일이 만들어졌습니다'),
        lines, {'PASS': OK, 'WARN': WARN, 'FAIL': BAD}.get(lvl, OK))
    if lvl == 'FAIL':
        print(BAD('판정 FAIL: 설치하지 않습니다. --no-quantize 로 다시 만들어 보세요.')); sys.exit(3)
    live = deliver(a, path)
    print()
    print(OK('완료') + DIM(f'  {time.time()-t0:.1f}s') + (f'  · 라이브 {live}' if live else '') + DIM(f'  · 기록 {short(str(record))}'))
    print(DIM('같은 설정으로 다시: ') + command_line(a))

if __name__ == '__main__':
    try: main()
    except KeyboardInterrupt: print('\n취소'); sys.exit(130)
