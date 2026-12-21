"""Model package (.wpk) format: build, verify, open.

A .wpk is a tar.gz. Its name is NNN_Name_V_WxH.wpk, like the FlexWATCH
convention, but everything a loader needs is inside:

    manifest.json   name, version, backend, input size, file hashes
    model.<ext>     model.onnx (PC backend) or model.bin (NPU backend). With protect=True (--protect) it is
                    model.<ext>.enc: encrypted with a key made from the licence (wsdk/protect.py)
    model.cfg       key=value text: pre/post-processing parameters
    labels.txt      one class label per line (index = line number)
    prepost.so      optional: the vendor's pre/post-processing library for the camera (include/wisecon_prepost.h)
    prepost.pc.so   optional: the same library built for a PC, used for the verdict and by the simulator
    postproc.py     optional, simulator only: custom decode(outputs, cfg, labels, geom, size) -> objects

cfg keys (all optional except OPERATION/WIDTH/HEIGHT):
    OPERATION     YOLO (raw 4+nc head) | YOLO_NMS (NMS inside model, N x 6) | CUSTOM
    WIDTH HEIGHT  model input size
    INPUT_FORMAT  RGB | BGR            (default RGB)
    INPUT_SCALE   float               (default 1/255)
    INPUT_MEAN    r,g,b                (default 0,0,0; subtracted after scale)
    LETTERBOX     1 | 0                (default 1: keep aspect, pad 114)
    CONF_TH       float               (default 0.25)
    IOU_TH        float               (default 0.45)
    MAX_OBJECTS   int                 (default 64)
    FPS           float               max inference rate for this model (default 10)
    Cnnn_TH       per-class threshold in percent, e.g. C000_TH=40
"""
import hashlib
import io
import json
import os
import re
import tarfile
import time

NAME_RE = re.compile(r'^(\d{3})_([A-Za-z0-9]+)_(\d+)_(\d+)x(\d+)\.wpk$')
MODEL_EXTS = ('.onnx', '.bin', '.nvtm')


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def parse_cfg(text):
    cfg = {}
    for line in text.splitlines():
        line = line.split('#', 1)[0].strip()
        if '=' in line:
            k, v = line.split('=', 1)
            cfg[k.strip().upper()] = v.strip()
    return cfg


def cfg_get(cfg, key, default, cast=str):
    v = cfg.get(key)
    if v is None or v == '':
        return default
    return cast(v)


def signing_bytes(files):
    """Canonical bytes covered by the signature: 'name:sha256\n' in name order."""
    return ''.join(f"{fn}:{files[fn]['sha256']}\n" for fn in sorted(files)).encode()


def sign(files, key, key_id):
    import hmac
    return {'alg': 'hmac-sha256', 'key_id': key_id,
            'value': hmac.new(key.encode(), signing_bytes(files), 'sha256').hexdigest()}


def check_signature(manifest, key):
    import hmac
    sig = manifest.get('signature')
    if not sig:
        raise ValueError('package is not signed')
    want = hmac.new(key.encode(), signing_bytes(manifest['files']), 'sha256').hexdigest()
    if not hmac.compare_digest(want, sig.get('value', '')):
        raise ValueError('signature mismatch')


def package_name(index, name, version, width, height):
    return f'{index:03d}_{name}_{version}_{width}x{height}.wpk'


def build(out_path, model_path, cfg_text, labels, name, version=1, index=1,
          backend='onnx', postproc_path=None, extra=None, target='pc', sign_key=None, key_id='default',
          prepost_path=None, prepost_pc_path=None, protect=False):
    """Write a .wpk. labels: list of str. Returns the manifest dict."""
    cfg = parse_cfg(cfg_text)
    for k in ('OPERATION', 'WIDTH', 'HEIGHT'):
        if k not in cfg:
            raise ValueError(f'cfg lacks {k}')
    ext = os.path.splitext(model_path)[1].lower()
    if ext not in MODEL_EXTS:
        raise ValueError(f'model extension {ext} not in {MODEL_EXTS}')
    if protect and not sign_key:
        raise ValueError('the model can only be protected in a signed package: it needs a licence')
    sealed = None
    if protect:
        from . import protect as _protect
        sealed = _protect.seal(open(model_path, 'rb').read(), sign_key, key_id)
    files = {} if protect else {'model' + ext: model_path}
    if postproc_path:
        files['postproc.py'] = postproc_path
    if prepost_path or prepost_pc_path:
        from . import prepost
        prepost.check_files(target, prepost_path, prepost_pc_path)
        if cfg['OPERATION'].upper() != 'CUSTOM':
            raise ValueError('a package with its own pre/post-processing library needs OPERATION=CUSTOM in model.cfg')
        if prepost_path:
            files[prepost.CAMERA_FILE] = prepost_path
        files[prepost.PC_FILE] = prepost_pc_path
    manifest = {
        'format': 'wpk/1',
        'name': name, 'version': version, 'index': index,
        'backend': backend, 'target': target,
        'input': {'width': int(cfg['WIDTH']), 'height': int(cfg['HEIGHT'])},
        'operation': cfg['OPERATION'],
        'classes': len(labels),
        **({'protect': {'alg': 'chacha20', 'key_id': key_id, 'file': 'model' + ext + '.enc'}} if protect else {}),
        **({'prepost': {'abi': 1}} if prepost_pc_path else {}),
        'created': time.strftime('%Y-%m-%dT%H:%M:%S'),
        'files': {},
    }
    if extra:
        manifest.update(extra)
    texts = {'model.cfg': cfg_text, 'labels.txt': '\n'.join(labels) + '\n'}
    for fn, p in files.items():
        manifest['files'][fn] = {'sha256': sha256_file(p), 'bytes': os.path.getsize(p)}
    if sealed is not None:
        manifest['files']['model' + ext + '.enc'] = {'sha256': hashlib.sha256(sealed).hexdigest(), 'bytes': len(sealed)}
    for fn, t in texts.items():
        b = t.encode()
        manifest['files'][fn] = {'sha256': hashlib.sha256(b).hexdigest(), 'bytes': len(b)}
    if sign_key:
        manifest['signature'] = sign(manifest['files'], sign_key, key_id)
    mbytes = json.dumps(manifest, indent=1, ensure_ascii=False).encode()
    with tarfile.open(out_path, 'w:gz') as tar:
        def add_bytes(fn, b):
            ti = tarfile.TarInfo(fn); ti.size = len(b); ti.mtime = int(time.time()); ti.mode = 0o644
            tar.addfile(ti, io.BytesIO(b))
        add_bytes('manifest.json', mbytes)
        if sealed is not None:
            add_bytes('model' + ext + '.enc', sealed)
        for fn, t in texts.items():
            add_bytes(fn, t.encode())
        for fn, p in files.items():
            tar.add(p, arcname=fn)
    return manifest


def verify(path, key=None, backend=None, target=None):
    """Check names, hashes, required members, optional signature and compatibility. Returns manifest."""
    with tarfile.open(path, 'r:gz') as tar:
        norm = lambda n: n[2:] if n.startswith('./') else n
        names = [norm(n) for n in tar.getnames()]
        byname = {norm(m.name): m for m in tar.getmembers()}
        for n in names:
            if n.startswith('/') or '..' in n.split('/'):
                raise ValueError(f'unsafe member {n}')
        if 'manifest.json' not in names:
            raise ValueError('manifest.json missing')
        manifest = json.load(tar.extractfile(byname['manifest.json']))
        if manifest.get('format') != 'wpk/1':
            raise ValueError('unknown format')
        for fn, meta in manifest['files'].items():
            if fn not in names:
                raise ValueError(f'{fn} listed but missing')
            h = hashlib.sha256(tar.extractfile(byname[fn]).read()).hexdigest()
            if h != meta['sha256']:
                raise ValueError(f'{fn} hash mismatch')
        if not any(fn.startswith('model.') for fn in manifest['files']):
            raise ValueError('no model file')
    if key:
        check_signature(manifest, key)
    if target and manifest.get('target', 'pc') not in (target, 'any'):
        raise ValueError(f"this package is built for {manifest.get('target')}, and this camera is {target}. Build it again for this camera")
    if backend and manifest.get('backend') != backend:
        raise ValueError(f"this package needs the {manifest.get('backend')} runtime, and this camera runs {backend}")
    return manifest


def check_name(path, manifest):
    """The file name is the slot id on the device: it must say what the package is."""
    stem = os.path.splitext(os.path.basename(path))[0]
    want = package_name(int(manifest.get('index', 0)), manifest.get('name', ''), int(manifest.get('version', 0)),
                        int(manifest['input']['width']), int(manifest['input']['height']))[:-4]
    if stem != want:
        raise ValueError(f'file name {stem} does not match package contents {want}')


def extract(path, dest, key=None, backend=None, target=None):
    """verify() then unpack into dest/<package stem>/. Returns that dir."""
    manifest = verify(path, key, backend, target)
    stem = os.path.splitext(os.path.basename(path))[0]
    d = os.path.join(dest, stem)
    os.makedirs(d, exist_ok=True)
    with tarfile.open(path, 'r:gz') as tar:
        for m in tar.getmembers():
            if m.isfile():
                m.name = m.name[2:] if m.name.startswith('./') else m.name
                tar.extract(m, d)
    return d, manifest


class Loaded:
    """A package on disk, read into memory (except the model itself)."""

    def __init__(self, directory):
        self.dir = directory
        self.manifest = json.load(open(os.path.join(directory, 'manifest.json')))
        self.cfg = parse_cfg(open(os.path.join(directory, 'model.cfg')).read())
        self.labels = [l.rstrip('\n') for l in open(os.path.join(directory, 'labels.txt')) if l.strip()]
        self.model_path = next(os.path.join(directory, fn) for fn in self.manifest['files'] if fn.startswith('model.') and fn != 'model.cfg')
        self.protected = self.model_path.endswith('.enc')
        pp = os.path.join(directory, 'postproc.py')
        self.postproc_path = pp if os.path.exists(pp) else None
        pc = os.path.join(directory, 'prepost.pc.so'); cam = os.path.join(directory, 'prepost.so')
        self.prepost_pc_path = pc if os.path.exists(pc) else None       # what a PC loads
        self.prepost_path = cam if os.path.exists(cam) else None        # what the camera loads
        self.width = int(self.cfg['WIDTH']); self.height = int(self.cfg['HEIGHT'])
        self.name = self.manifest['name']
        self.id = os.path.basename(directory)

    def model_source(self, sign_key=None):
        """What a backend opens: the path of the model file, or its bytes when the package keeps it encrypted."""
        if not self.protected:
            return self.model_path
        from . import protect
        return protect.unseal(open(self.model_path, 'rb').read(), sign_key)
