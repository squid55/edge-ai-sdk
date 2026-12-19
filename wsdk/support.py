"""Shared by the terminal tool and the Imager: support bundle (job record + environment, never the model) and
response files (.ini, sections like SDK Manager's) that make a GUI choice replayable from the command line."""
import configparser, io, json, os, platform, sys, zipfile
from . import __version__, compile_server as cs


def environment():
    env = {'wsdk': __version__, 'python': sys.version.split()[0], 'platform': platform.platform(), 'calib': cs.CALIB, 'eval': cs.EVAL_IMAGES,
           'calib_count': len([f for f in os.listdir(cs.CALIB) if f.endswith('.jpg')]) if cs.CALIB and os.path.isdir(cs.CALIB) else 0,
           'toolchains': {t: bool(os.environ.get(f'WSDK_TC_{t.upper()}')) for t in ('nt98566', 'nt9869x', 'en683', 'en675')}}
    for mod in ('onnx', 'onnxruntime', 'numpy', 'cv2'):
        try:
            env[mod] = __import__(mod).__version__
        except Exception:  # noqa
            env[mod] = None
    return env


def bundle(job):
    """zip bytes: job.json, environment.json, toolchain log if any, README. The model file is not included."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('job.json', json.dumps({k: v for k, v in job.items() if k != 't0'}, ensure_ascii=False, indent=1))
        z.writestr('environment.json', json.dumps(environment(), ensure_ascii=False, indent=1))
        log = os.path.join(cs.JOBS_DIR, str(job.get('id')) + '.log')
        if os.path.exists(log):
            z.write(log, 'toolchain.log')
        z.writestr('README.txt', 'Wisecon Edge AI support bundle: job record, tool environment and vendor toolchain log. The model file is NOT included.\n')
    return buf.getvalue()


def tool_name(sub='make'):
    """How to spell the terminal tool on this machine: 'wisecon make' once installed, 'python -m wsdk.compile' from a checkout."""
    import shutil, sys
    if os.path.basename(sys.argv[0]).split()[0] == 'wisecon' or shutil.which('wisecon') or getattr(sys, 'frozen', False):
        return 'wisecon ' + sub
    return {'make': 'python -m wsdk.compile', 'imager': 'python -m wsdk.imager', 'cameras': 'python -m wsdk.discover'}[sub]


LICENSE_DEFAULT = os.path.expanduser('~/.wisecon/license.txt')


def load_license(path=None):
    """'<customer_id> <sign_key>' -> {'customer','sign_key','path'} or None. Default file ~/.wisecon/license.txt."""
    p = path or os.environ.get('WSDK_LICENSE') or LICENSE_DEFAULT
    try:
        parts = open(p).read().split()
        if len(parts) >= 2:
            return {'customer': parts[0], 'sign_key': parts[1], 'path': p}
    except OSError:
        pass
    return None


def install_license(text):
    """Validate and store a licence file's text as the default licence. Returns the parsed licence."""
    parts = text.split()
    if len(parts) < 2 or not parts[0].isalnum() or len(parts[1]) < 8:
        raise ValueError('licence file format: expected "<customer_id> <sign_key>" on one line')
    os.makedirs(os.path.dirname(LICENSE_DEFAULT), exist_ok=True)
    with open(LICENSE_DEFAULT, 'w') as f:
        f.write(f'{parts[0]} {parts[1]}\n')
    os.chmod(LICENSE_DEFAULT, 0o600)
    return load_license(LICENSE_DEFAULT)


RESPONSE_KEYS = {'model': ('onnx', 'labels', 'cfg', 'name', 'index', 'version'), 'camera': ('target', 'quantize', 'calib', 'eval', 'license'), 'after': ('install', 'sd', 'out')}


def write_response(path, values):
    """values: dict with the keys above (quantize as '0'/'1'). Writes an .ini a person can read and edit."""
    cp = configparser.ConfigParser(allow_no_value=True)
    cp.optionxform = str
    cp['model'] = {k: str(values[k]) for k in RESPONSE_KEYS['model'] if values.get(k) not in (None, '')}
    cp['camera'] = {k: str(values[k]) for k in RESPONSE_KEYS['camera'] if values.get(k) not in (None, '')}
    cp['after'] = {k: str(values[k]) for k in RESPONSE_KEYS['after'] if values.get(k) not in (None, '')}
    with open(path, 'w') as f:
        f.write('; Wisecon Edge AI response file. Run: ' + tool_name() + ' --response-file ' + os.path.basename(path) + '\n')
        cp.write(f)


def read_response(path):
    if path.endswith('.json'):
        return json.load(open(path))
    cp = configparser.ConfigParser(allow_no_value=True); cp.optionxform = str; cp.read(path)
    out = {}
    for sec in cp.sections():
        out.update({k: v for k, v in cp[sec].items()})
    if 'index' in out: out['index'] = int(out['index'])
    if 'quantize' in out: out['no_quantize'] = out.pop('quantize') in ('0', 'false', 'no')
    return out
