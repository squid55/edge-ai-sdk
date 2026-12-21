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
from . import term

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
DEFAULT_CFG = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'defaults', 'yolov8n_coco.cfg')
STATE_DIR = os.path.expanduser('~/.wisecon'); LAST = os.path.join(STATE_DIR, 'last.json')

# ---- terminal helpers (stdlib only; colour off when not a tty or NO_COLOR)
TTY = sys.stdout.isatty() and not os.environ.get('NO_COLOR')
def c(code, s): return f'\033[{code}m{s}\033[0m' if TTY else s
B = lambda s: c('1', s); DIM = lambda s: c('2', s); OK = lambda s: c('32', s); BAD = lambda s: c('31', s); WARN = lambda s: c('33', s); BLUE = lambda s: c('34', s)

class Step:
    """[2/4] Convert INT8 ⠋ ... -> ✓ 7.9s  detail"""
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
        try: a = term.read_line(B('? ') + q + (' [Y/n]: ' if default else ' [y/N]: ')).strip().lower()
        except EOFError: a = ''
        if not a: return default
        if a in ('y', 'yes'): return True
        if a in ('n', 'no'): return False
        print(BAD('   y or n'))

def _wrap(line, inner):
    """Split one line so each piece fits in `inner` cells. It breaks at spaces, and inside a word only when the word alone
    is too long (a path). Continuation lines are indented under the text after a label. A colour around the whole line is kept on every piece."""
    if width(line) <= inner: return [line]
    m = re.fullmatch(r'(\033\[[0-9;]*m)(.*)\033\[0m', line, re.S)
    pre, post, plain = (m.group(1), '\033[0m', m.group(2)) if m and '\033' not in m.group(2) else ('', '', re.sub(r'\033\[[0-9;]*m', '', line))
    m = re.match(r'(\S+ {2,})', plain)
    indent = ' ' * (len(m.group(1)) if m and len(m.group(1)) <= 10 and len(m.group(1)) < inner // 2 else 0)
    out, cur = [], ''
    def push(word):
        nonlocal cur
        while width(cur + word) > inner:                    # the word alone does not fit: cut it by cells
            room, k = inner - width(cur), 0
            while k < len(word) and width(word[:k + 1]) <= room: k += 1
            if k == 0 and cur.strip(): out.append(cur.rstrip()); cur = indent; continue
            k = max(k, 1); out.append(cur + word[:k]); word = word[k:]; cur = indent
        cur += word
    for n, word in enumerate(plain.split(' ')):
        if n == 0: push(word); continue
        if cur.strip() and width(cur) + 1 + width(word) > inner and width(indent + word) <= inner:
            out.append(cur.rstrip()); cur = indent; push(word)
        elif cur.strip() or not out: cur += ' '; push(word)
        else: push(word)
    if cur.strip(): out.append(cur)
    return [pre + r + post for r in out]


def box(title, lines, color=OK):
    """A closed rectangle: title in the top edge, lines wrapped to the terminal width."""
    cols = shutil.get_terminal_size((100, 20)).columns
    inner = max(20, min(max([width(title) + 2] + [width(l) for l in lines]), cols - 4))
    inner = max(inner, width(title) + 2)                        # a narrow terminal never cuts the title
    rows = [r for l in lines for r in _wrap(l, inner)]
    print(color('┌─ ' + title + ' ' + '─' * max(0, inner - width(title) - 1) + '┐'))
    for r in rows: print(color('│ ') + r + ' ' * max(0, inner - width(r)) + color(' │'))
    print(color('└' + '─' * (inner + 2) + '┘'))

def ask(q, default=None, choices=None, validate=None, files=None):
    """One question. choices: list of (value, label) shown numbered. files: glob pattern(s) offered as a numbered list."""
    if choices and term.interactive():      # a list on a terminal: arrow keys
        vals = [v for v, _ in choices]
        i = term.select(q if q != 'Number' else 'Choose', [lbl for _, lbl in choices], vals.index(default) if default in vals else 0)
        if i is not None:
            return vals[i]
    while True:
        hint = ''
        if choices:
            for i, (v, lbl) in enumerate(choices, 1):
                print(f'   {i}) {lbl}' + (DIM('  (default)') if v == default else ''))
        if files:
            found = sorted(set(itertools.chain.from_iterable(glob.glob(p) for p in files)))[:12]
            for i, f in enumerate(found, 1): print(f'   {i}) {f}')
            if found: hint = ' (number or path)'
        d = f' [{default}]' if default not in (None, '') else ''
        if choices and default in [v for v, _ in choices]:
            d = f' [{[v for v, _ in choices].index(default) + 1}]'
        try:
            a = term.read_line(B('? ') + q + hint + d + ': ').strip()
        except EOFError:
            a = ''
        if not a and default is not None: a = str(default)
        if choices:
            vals = [v for v, _ in choices]
            if a.isdigit() and 1 <= int(a) <= len(choices): a = vals[int(a) - 1]
            if a not in vals: print(BAD('   choose a number')); continue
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
    print(B(f'Wisecon Edge AI v{__version__}: your model to a camera package') + DIM('   Enter = default, Ctrl-C = cancel'))
    last = {}
    try: last = json.load(open(LAST))
    except Exception: pass

    section(1, 4, 'Model')
    a.onnx = ask('Model file (.onnx or .pt)', a.onnx or last.get('onnx'), files=['*.onnx', '*.pt', '**/*.onnx', '**/*.pt', os.path.expanduser('~/Downloads/*.onnx'), os.path.expanduser('~/Downloads/*.pt')],
                 validate=lambda v: None if os.path.isfile(v) and v.endswith(('.onnx', '.pt')) else 'no such file, or not .onnx/.pt')
    from .ptexport import onnx_names
    has_names = a.onnx.endswith('.pt') or bool(onnx_names(open(a.onnx, 'rb').read()))
    if has_names:
        a.labels = ask('Class names file (Enter = use the names stored in the model)', a.labels or (last.get('labels') if last.get('onnx') == a.onnx else None),
                       validate=lambda v: None if not v or os.path.isfile(v) else 'no such file') or None
    else:
        a.labels = ask('Class names file (labels.txt, one per line)', a.labels or last.get('labels'), files=['*.txt', '**/labels*.txt'],
                       validate=lambda v: None if os.path.isfile(v) else 'no such file')
    a.name = ask('Name (letters and digits)', a.name or last.get('name') or os.path.splitext(os.path.basename(a.onnx))[0].title().replace('_', '')[:12],
                 validate=lambda v: None if v.isalnum() and len(v) <= 32 else 'letters and digits only, up to 32')
    a.index = int(ask('Slot number (0-999, same number replaces)', a.index if a.index is not None else last.get('index', 10), validate=lambda v: None if str(v).isdigit() and int(v) <= 999 else '0 to 999'))

    section(2, 4, 'Camera')
    st = Step(None, None, 'Find cameras'); cams = find(1.5); a._cams = cams
    st.done(f'{len(cams)} found' if cams else DIM('none (no camera is on in this network)'))
    a._cam = None
    if cams:
        pick = ask('Number', cams[0]['url'], choices=[(c['url'], f"{c.get('host','')}  {c['url']}  v{c.get('version')}  {TARGET_INFO.get(c.get('target'), {}).get('label', c.get('target'))}"
                                                     + (DIM('  signature required') if c.get('requires_signature') else '')) for c in cams] + [('none', 'No camera, only make the file')])
        if pick != 'none': a._cam = pick
    if a._cam:
        a.target = next(c.get('target') for c in cams if c['url'] == a._cam)
        print(DIM('  Target: ') + TARGET_INFO.get(a.target, {}).get('label', a.target) + DIM('  (taken from the camera)'))
    else:
        a.target = ask('Target', a.target if a.target != 'pc' else last.get('target', 'pc'),
                       choices=[(t['target'], t['label'] + ('' if t['ready'] else DIM('  (no toolchain on this PC)'))) for t in targets()])
    lic = load_license(a.license)
    needs = bool(a._cam and next(c.get('requires_signature') for c in cams if c['url'] == a._cam))
    print(DIM('  Licence: ') + (f"{lic['customer']}  {DIM(short(lic['path']))}" if lic else 'none, the package will be unsigned' + DIM(' (test only, runs on development cameras)')))
    if needs and not lic: print(WARN('  This camera accepts signed packages only. Give a licence file.'))
    lp = ask('Licence file (Enter = ' + ('keep' if lic else 'unsigned') + ')', '', validate=lambda v: None if not v or os.path.isfile(v) else 'no such file')
    if lp:
        try:
            lic = install_license(open(lp).read()); print(OK('  ✓ ') + f"licence saved: {lic['customer']} in {short(lic['path'])}")
        except ValueError as e:
            print(BAD('  ' + str(e)))
    a.license = lic and lic['path']

    section(3, 4, 'Options')
    a.no_quantize = not ask_yn('INT8 quantisation (fast on the camera, accuracy is verified)', True)
    if not a.no_quantize:
        a.calib = ask('Calibration images folder (site photos, .jpg; Enter = none, build FP32)', a.calib or last.get('calib') or '', validate=lambda v: None if not v or os.path.isdir(v) else 'no such folder') or None
        if a.calib:
            n = len([f for f in os.listdir(a.calib) if f.lower().endswith(('.jpg', '.jpeg', '.png'))])
            print(DIM(f'  {n} images') + (WARN('  (fewer than 50: accuracy may vary)') if n < 50 else ''))
        else:
            a.no_quantize = True; print(DIM('  no calibration images: building FP32'))
    a.eval = ask('Verification images folder' + (' (Enter = verify on 20 calibration images)' if a.calib and not a.no_quantize else ' (Enter = none, no verdict)'),
                 a.eval or last.get('eval') or '', validate=lambda v: None if not v or os.path.isdir(v) else 'no such folder') or None

    section(4, 4, 'After')
    nxt = ask('Number', 'install' if a._cam else 'file', choices=[('install', 'Send to the camera and run'), ('file', 'Only make the file'), ('sd', 'Copy to a memory card')])
    if nxt == 'install':
        if a._cam: a.install = a._cam
        elif cams:
            a.install = ask('Camera', cams[0]['url'], choices=[(c['url'], f"{c.get('host','')}  {c['url']}") for c in cams] + [('manual', 'Type an address')])
            if a.install == 'manual': a.install = ask('Camera address', last.get('install') or 'http://192.168.10.105:8080')
        else:
            print(DIM('  No camera found in this network (UDP 18080). Type its address.'))
            a.install = ask('Camera address', last.get('install') or 'http://192.168.10.105:8080')
    if nxt == 'sd': a.sd = ask('Card folder', last.get('sd') or '/media', validate=lambda v: None if os.path.isdir(v) else 'no such folder')
    print()
    return a

def command_line(a):
    import shlex
    def q(p):                                                   # shell-safe, and ~ still expands
        p = short(p)
        return '~/' + shlex.quote(p[2:]) if p.startswith('~/') else shlex.quote(p)
    from .support import tool_name
    parts = [tool_name(), f'--onnx {q(a.onnx)}'] + ([f'--labels {q(a.labels)}'] if a.labels else []) + [f'--name {a.name}', f'--index {a.index}']
    if a.target != 'pc': parts.append(f'--target {a.target}')
    if a.version != 1: parts.append(f'--version {a.version}')
    if a.no_quantize: parts.append('--no-quantize')
    if a.no_eval: parts.append('--no-eval')
    if getattr(a, 'split_head', False): parts.append('--split-head')
    if a.calib: parts.append(f'--calib {q(a.calib)}')
    if a.eval and not getattr(a, '_eval_from_calib', False): parts.append(f'--eval {q(a.eval)}')
    if a.cfg != DEFAULT_CFG: parts.append(f'--cfg {q(a.cfg)}')
    if getattr(a, 'protect', False): parts.append('--protect')
    if getattr(a, 'prepost', None): parts.append(f'--prepost {q(a.prepost)}')
    if getattr(a, 'prepost_pc', None): parts.append(f'--prepost-pc {q(a.prepost_pc)}')
    if a.server: parts.append(f'--server {a.server}')
    if a.install: parts.append(f'--install {a.install}')
    if a.sd: parts.append(f'--sd {q(a.sd)}')
    if a.out != 'out': parts.append(f'--out {q(a.out)}')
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
        print(DIM('Response file: ') + a.export_response_file)

# ---- compile: local (default) or through a service
def export_logs(a, job):
    if a.export_logs:
        from .support import bundle
        os.makedirs(a.export_logs, exist_ok=True); f = os.path.join(a.export_logs, f"support-{job['id']}.zip")
        open(f, 'wb').write(bundle(job)); print(DIM('Support bundle: ') + f)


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
        if stage == 'preflight': step[0] = Step(1, n, 'Check')
        elif stage == 'preflight.done':
            f = kw['facts']; sh = f['input']['shape']; step[0].done(f"opset {f['opset']}, input {sh[3]}x{sh[2]}, {kw['labels']} classes, {f['nodes']} operations")
        elif stage == 'compile': step[0] = Step(2, n, 'Convert INT8' if kw['quantize'] else 'Convert FP32')
        elif stage == 'compile.done':
            i = kw['info']; o = i.get('ops') or {}
            step[0].done((f"converted by the {i['device_model']} toolchain" if i.get('device_model') else f"{o.get('int8', 0)} Conv/MatMul to INT8, {o.get('fp32', 0)} operations stay FP32" if i.get('quantized') else 'kept as it is, no quantisation') + (WARN(f"  {len(i['warnings'])} note(s)") if i.get('warnings') else ''))
        elif stage == 'eval': step[0] = Step(3, n, 'Verify')
        elif stage == 'eval.done':
            v = kw['verdict']; r = kw.get('report') or {}
            if step[0] is None or step[0].i != 3: step[0] = Step(3, n, 'Verify')
            col = {'PASS': OK, 'WARN': WARN, 'FAIL': BAD}.get(v['level'], DIM)
            step[0].done(col(v['level']) + '  ' + v['reason'] + (f"  ({r.get('images')} images, on this PC {r.get('ref_ms')} to {r.get('test_ms')} ms)" if r.get('test_ms') else ''), ok=v['level'] != 'FAIL')
        elif stage == 'sign':
            s = Step(4, n, 'Package'); s.done('signed, ' + customer['customer'] if customer else 'unsigned (test only)')
    try:
        manifest = cs.compile_request(fields, files, path, customer, job, progress)
    except cs.CompileError as e:
        if step[0] and not step[0].stop: step[0].done(BAD(e.body['what']), ok=False)
        job.update(status='failed', error=e.body); cs.job_save(job); export_logs(a, job)
        box('Failed: ' + e.body['what'], ['Why     ' + e.body['why'], 'Fix     ' + e.body['fix'], DIM(f"Record  {short(os.path.join(cs.JOBS_DIR, job['id'] + '.json'))}")], BAD); sys.exit(2)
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
    if not a.key: sys.exit('The service needs an API key: --key or WSDK_API_KEY')
    s = Step(1, 1, 'Service build')
    body, ctype = multipart(fields, files)
    req = urllib.request.Request(a.server.rstrip('/') + '/compile', data=body, method='POST', headers={'Content-Type': ctype.decode(), 'X-Api-Key': a.key})
    try:
        with urllib.request.urlopen(req, timeout=1800) as r: data = r.read(); h = r.headers
    except urllib.error.HTTPError as e:
        s.done(BAD('failed'), ok=False)
        try:
            err = json.loads(e.read().decode()).get('error', {})
            box('Failed: ' + str(err.get('what')), ['Why     ' + str(err.get('why')), 'Fix     ' + str(err.get('fix')), DIM('Record  ' + str(err.get('job_url')))], BAD)
        except json.JSONDecodeError: print(BAD(f'HTTP {e.code}'))
        sys.exit(2)
    except urllib.error.URLError as e:
        s.done(BAD('cannot connect'), ok=False); sys.exit(f'Cannot reach the service: {a.server} ({e.reason})')
    fn = h.get('Content-Disposition', '').split('filename="')[-1].rstrip('"')
    os.makedirs(a.out, exist_ok=True); path = os.path.join(a.out, fn); open(path, 'wb').write(data)
    man = json.loads(h.get('X-Manifest', '{}')); s.done(f"{fn}  job {h.get('X-Job-Url')}")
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
        if not cams: sys.exit('--install auto: no camera found')
        if len(cams) > 1: print(WARN(f'{len(cams)} cameras found, sending to the first: ') + ', '.join(c['url'] for c in cams))
        a.install = cams[0]['url']
    if a.sd:
        if not os.path.isdir(a.sd): sys.exit(f'No such card folder: {a.sd}')
        for old in os.listdir(a.sd):
            if old.endswith('.wpk') and old.split('_')[0] == fn.split('_')[0] and old != fn: os.remove(os.path.join(a.sd, old))
        shutil.copy(path, os.path.join(a.sd, fn))
        try: os.sync()
        except Exception: pass
        print(OK('  ✓ ') + f'copied to the card: {os.path.join(a.sd, fn)}. Put it in the camera: it installs and runs the package and writes {fn[:-4]}.result.txt')
    if a.install:
        dev = a.install.rstrip('/'); dev = dev if dev.startswith('http') else 'http://' + dev
        s = Step(1, 2, 'Install')
        try:
            try:
                j = json.loads(urllib.request.urlopen(urllib.request.Request(f'{dev}/api/upload?name={fn}', data=open(path, 'rb').read(), method='POST'), timeout=120).read().decode())
            except urllib.error.HTTPError as e:      # the camera answers 4xx with {"error": ...}: that is the message, not a connection problem
                try: j = json.loads(e.read().decode())
                except Exception: j = {'error': f'HTTP {e.code}'}
            if j.get('error'):
                s.done(BAD(j['error']), ok=False)
                if 'not signed' in j['error']: print(BAD('This camera accepts signed packages only. Build again with a licence: --license FILE or ~/.wisecon/license.txt'))
                sys.exit(3)
            st = json.loads(urllib.request.urlopen(urllib.request.Request(f"{dev}/api/models/{j['id']}/start", method='POST'), timeout=60).read().decode())
            s.done(f"{j['id']} " + ('running' if st.get('state') == 'running' else str(st.get('state'))) + (BAD('  ' + st['error']) if st.get('error') else ''), ok=not st.get('error'))
            if not st.get('error'):
                v = Step(2, 2, 'First frames')
                m = verify_on_camera(dev, j['id'])
                if m: v.done(f"the camera is processing: {m['stats']['frames']} frames, inference {m['stats']['infer_ms']} ms"); return f'{dev}/#live'
                else: v.done(WARN('no frame processed in 20 s: check the video input of the camera') + f"   {dev}/", ok=False)
        except urllib.error.URLError as e:
            s.done(BAD('cannot connect'), ok=False); sys.exit(f'Cannot reach the camera: {dev} ({getattr(e, "reason", e)})')

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--onnx', '--model', dest='onnx', help='.onnx, or an Ultralytics .pt'); ap.add_argument('--labels', help='optional when the model carries its class names'); ap.add_argument('--cfg', default=DEFAULT_CFG)
    ap.add_argument('--name'); ap.add_argument('--index', type=int); ap.add_argument('--version', type=int, default=1); ap.add_argument('--target', default='pc')
    ap.add_argument('--no-quantize', action='store_true'); ap.add_argument('--split-head', action='store_true', help='two outputs (boxes, scores) instead of one joined head: the layout camera converters use. Always on for camera targets'); ap.add_argument('--no-eval', action='store_true')
    ap.add_argument('--prepost', help='your pre/post-processing library built for the camera (needs OPERATION=CUSTOM in --cfg)'); ap.add_argument('--prepost-pc', help='the same library built for this PC: used for the verdict and by the simulator')
    ap.add_argument('--protect', action='store_true', help='encrypt the model inside the package with a key made from the licence: only a camera that holds the same licence key opens it. Needs a licence')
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
        for cm in find(1.5): print(f"{cm['url']:28} {cm.get('host','')[:24]:24} v{cm.get('version')} {cm.get('target')} models {cm.get('models')} running {cm.get('running')}")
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
    for what, f in (('model file (--onnx)', a.onnx), ('class names file (--labels)', a.labels), ('settings file (--cfg)', a.cfg),
                    ('camera library (--prepost)', a.prepost), ('PC library (--prepost-pc)', a.prepost_pc)):
        if f and not os.path.isfile(f):
            box('Failed: file not found', [f'Why     {what}: {f}', f'Fix     Check the path. The current folder is {short(os.getcwd())}'], BAD); sys.exit(2)
    for what, d in (('calibration images folder (--calib)', a.calib), ('verification images folder (--eval)', a.eval)):
        if d and not os.path.isdir(d):
            box('Failed: folder not found', [f'Why     {what}: {d}', f'Fix     Check the path. The current folder is {short(os.getcwd())}'], BAD); sys.exit(2)
    if a.no_eval: a.eval = None
    elif not a.eval and a.calib and not a.no_quantize and not a.server:
        a.eval = a.calib; a._eval_from_calib = True     # a verdict always: judge on 20 of the calibration images
    save_last(a)
    if a.print_command: print(command_line(a)); return
    from . import compile_server as _cs
    from .ptexport import prepare, is_pt
    model_bytes = open(a.onnx, 'rb').read(); cfg_bytes = open(a.cfg, 'rb').read()
    st = Step(None, None, '.pt to ONNX') if is_pt(model_bytes) else None
    try:
        model_bytes, labels_bytes, prep = prepare(model_bytes, open(a.labels, 'rb').read() if a.labels else None, cfg_bytes.decode(), cfg_auto=(a.cfg == DEFAULT_CFG))
    except _cs.CompileError as e:
        if st: st.done(BAD(e.body['what']), ok=False)
        box('Failed: ' + e.body['what'], ['Why     ' + e.body['why'], 'Fix     ' + e.body['fix']], BAD); sys.exit(2)
    if st: st.done(f"exported with Ultralytics {prep.get('ultralytics')}")
    nl = len(prep['names'])
    if prep['labels_from'] == 'model': print(DIM('  Class names      read from the model: ') + ', '.join(prep['names'][:6]) + (' …' if nl > 6 else ''))
    if prep['warning']: print(WARN('  Note  ') + prep['warning'])
    cfg_bytes = prep['cfg']
    if prep['cfg_fitted']: print(DIM('  Settings         fitted to the model: ') + f"input {prep['cfg_fitted'][0]}x{prep['cfg_fitted'][1]}")
    if prep['cfg_note']: print(WARN('  Note  ') + prep['cfg_note'])
    print(DIM('Summary  ') + f"{os.path.basename(a.onnx)} ({nl} classes) to {a.name}, slot {a.index}, {a.target}, "
          + ('FP32' if a.no_quantize else 'INT8' + (f" ({len(os.listdir(a.calib))} calibration images" + (', verdict on 20 of them' if getattr(a, '_eval_from_calib', False) else '') + ')' if a.calib else ''))
          + (', verify on ' + short(a.eval) if a.eval and not getattr(a, '_eval_from_calib', False) else '')
          + ((', install on the camera found' if a.install == 'auto' else f', install on {a.install}') if a.install else '') + (f', copy to card {a.sd}' if a.sd else ''))
    files = {'onnx': model_bytes, 'cfg': cfg_bytes, 'labels': labels_bytes}
    if a.prepost: files['prepost'] = open(a.prepost, 'rb').read()
    if a.prepost_pc: files['prepost_pc'] = open(a.prepost_pc, 'rb').read()
    fields = {'name': a.name, 'index': str(a.index), 'version': str(a.version), 'target': a.target, 'quantize': '0' if a.no_quantize else '1', 'eval': '0' if a.no_eval else '1'}
    if a.split_head: fields['split'] = '1'
    if a.protect: fields['protect'] = '1'
    t0 = time.time()
    path, man, record = compile_remote(a, fields, files) if a.server else compile_local(a, fields, files)
    comp = man.get('compile', {}); v = comp.get('verdict') or {}; r = comp.get('report') or {}
    lvl = v.get('level')
    lines = [B(short(os.path.abspath(path))) + DIM(f'  {human(os.path.getsize(path))}'),
             f"Verdict {lvl}: {v.get('reason')}" if lvl != 'NOEVAL' else DIM('No verdict: ' + (v.get('reason') if comp.get('device_model') else 'there were no images to verify on (--eval or --calib)')),
             ('INT8' if comp.get('quantized') else 'FP32') + (f", {r['test_ms']} ms on this PC (for reference)" if r.get('test_ms') else '') + (f", signed {man['signature']['key_id']}" + (', model encrypted' if man.get('protect') else '') if man.get('signature') else ', unsigned (test only)')]
    lines += [WARN('Note  ' + w) for w in comp.get('warnings') or [] if w not in str(v.get('reason'))]
    print()
    box({'PASS': 'Package created', 'WARN': 'Package created, check the note', 'FAIL': 'Package created, do not use it', 'NOEVAL': 'Package created'}.get(lvl, 'Package created'),
        lines, {'PASS': OK, 'WARN': WARN, 'FAIL': BAD}.get(lvl, OK))
    if lvl == 'FAIL':
        print(BAD('Verdict FAIL: not installed. Try again with --no-quantize.')); sys.exit(3)
    live = deliver(a, path)
    print()
    print(OK('Done') + DIM(f'  {time.time()-t0:.1f}s') + (f'   Live view {live}' if live else '') + DIM(f'   Record {short(str(record))}'))
    print(DIM('Run again with the same settings: ') + command_line(a))

if __name__ == '__main__':
    try: main()
    except KeyboardInterrupt: print('\nCancelled'); sys.exit(130)
