"""Model protection: the cipher against the published test vector and OpenSSL, the package keeps no readable model,
the simulator and the C daemon open it with the licence and with nothing else, and a simulator that checks no
signatures does not run code from a package.
    python tests/test_protect.py
"""
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from wsdk import pkg, protect                                    # noqa: E402

CFG = "OPERATION=YOLO\nWIDTH=640\nHEIGHT=384\n"
LABELS = [l.strip() for l in open(os.path.join(ROOT, 'tests', 'fixtures', 'pkgdir', 'labels.txt')) if l.strip()]
n = 0


def check(cond, msg):
    global n; n += 1
    if not cond:
        print('FAIL', msg); sys.exit(1)
    print('ok  ', msg)


def refused(fn, needle, msg):
    try:
        fn()
    except ValueError as e:
        check(needle in str(e), f'{msg}: "{str(e)[:80]}"')
    else:
        check(False, msg + ' must be refused')


# ---- the cipher
key = bytes(range(32)); nonce = bytes.fromhex('000000000000004a00000000')
pt = b"Ladies and Gentlemen of the class of '99: If I could offer you only one tip for the future, sunscreen would be it."
ct = protect.chacha20(pt, key, nonce, 1)
check(ct.hex().startswith('6e2e359a2568f98041ba0728dd0d6981e97e7aec1d4360c20a27afccfd9fae0b') and ct.hex().endswith('87 4d'.replace(' ', '')),
      'ChaCha20 gives the RFC 8439 section 2.4.2 cipher text')
big = os.urandom(3_000_007); n2 = os.urandom(12); c2 = protect.chacha20(big, key, n2, 1)
if shutil.which('openssl'):
    r = subprocess.run(['openssl', 'enc', '-chacha20', '-K', key.hex(), '-iv', ((1).to_bytes(4, 'little') + n2).hex()], input=big, capture_output=True)
    check(r.returncode == 0 and r.stdout == c2, 'OpenSSL gives the same bytes on 3 MB (an odd length, many blocks)')
check(protect.chacha20(c2, key, n2, 1) == big, 'the same call decrypts')

model_bytes = b'MODEL-MARKER-0123456789' + os.urandom(200_000)
blob = protect.seal(model_bytes, 'licence-secret', 'cust-01')
check(protect.is_sealed(blob) and b'MODEL-MARKER' not in blob and len(blob) == len(model_bytes) + 8 + 1 + 7 + 12 + 32, 'sealed file: header, customer id, nonce, hash, then the data; the model is not readable in it')
check(protect.unseal(blob, 'licence-secret') == model_bytes, 'the licence opens it')
check(protect.seal(model_bytes, 'licence-secret', 'cust-01') != blob, 'sealing twice gives different bytes (fresh nonce)')
refused(lambda: protect.unseal(blob, 'other-secret'), 'this licence does not open it', 'another licence')
refused(lambda: protect.unseal(blob, None), 'locked to the licence of cust-01', 'no licence')

with tempfile.TemporaryDirectory() as td:
    # ---- the package
    model = os.path.join(td, 'm.bin'); open(model, 'wb').write(model_bytes)
    out = os.path.join(td, pkg.package_name(5, 'Locked', 1, 640, 384))
    m = pkg.build(out, model, CFG, LABELS, 'Locked', 1, 5, backend='vendor_ai', target='nt98566', sign_key='licence-secret', key_id='cust-01', protect=True)
    check('model.bin.enc' in m['files'] and 'model.bin' not in m['files'] and m['protect']['key_id'] == 'cust-01', 'a protected package lists model.bin.enc, not model.bin')
    raw = b''.join(tarfile.open(out).extractfile(mem).read() for mem in tarfile.open(out).getmembers())
    check(b'MODEL-MARKER' not in raw and b'MODEL-MARKER' not in open(out, 'rb').read(), 'the model cannot be read from the package file')
    check(pkg.verify(out, key='licence-secret')['name'] == 'Locked', 'hashes and signature cover the encrypted file')
    d, _ = pkg.extract(out, td, key='licence-secret'); L = pkg.Loaded(d)
    check(L.protected and L.model_source('licence-secret') == model_bytes, 'installed package: the licence gives back the exact model, in memory')
    refused(lambda: L.model_source('wrong'), 'does not open it', 'installed package with another licence')
    plain = os.path.join(td, pkg.package_name(6, 'Open', 1, 640, 384))
    m2 = pkg.build(plain, model, CFG, LABELS, 'Open', 1, 6, backend='vendor_ai', target='nt98566', sign_key='licence-secret', key_id='cust-01')
    check('model.bin' in m2['files'] and 'protect' not in m2, 'without --protect a signed package keeps the model readable, as before')
    m3 = pkg.build(os.path.join(td, pkg.package_name(7, 'Test', 1, 640, 384)), model, CFG, LABELS, 'Test', 1, 7, backend='vendor_ai', target='nt98566')
    check('model.bin' in m3['files'] and 'protect' not in m3, 'an unsigned package: model readable')
    refused(lambda: pkg.build(os.path.join(td, 'x.wpk'), model, CFG, LABELS, 'X', 1, 8, protect=True, backend='vendor_ai'), 'needs a licence', 'protect without a licence')

    # ---- the C daemon
    aid = os.path.join(ROOT, 'camera', 'aid')
    subprocess.run(['make', '-C', os.path.join(ROOT, 'camera')], check=True, capture_output=True)

    def run_aid(env, *args):
        p = subprocess.run([aid, '--backend', 'mock', '--ctl', os.path.join(td, 'ctl'), '--once', *args, '--load', d], capture_output=True, text=True, timeout=20,
                           env={**{k: v for k, v in os.environ.items() if k != 'AID_LICENSE_KEY'}, 'AID_MOCK_ECHO': '1', **env})
        return p.returncode, p.stdout, p.stderr
    want = f'mock: model {len(model_bytes)} bytes, starts {model_bytes[:8].hex()}'
    rc, so, se = run_aid({'AID_LICENSE_KEY': 'licence-secret'})
    check(rc == 0 and want in se and '"objects"' in so, 'C daemon with the licence: the backend receives the exact model and results come out')
    kf = os.path.join(td, 'key.txt'); open(kf, 'w').write('licence-secret\n')
    rc, so, se = run_aid({}, '--license-key-file', kf)
    check(rc == 0 and want in se, 'the licence can come from a file (--license-key-file)')
    rc, so, se = run_aid({'AID_LICENSE_KEY': 'other-secret'})
    check(rc == 1 and "licence does not open it" in so and 'mock: model' not in se, 'C daemon with another licence: refused, the backend is never given anything')
    rc, so, se = run_aid({})
    check(rc == 1 and 'has no licence key' in so, 'C daemon without a licence: refused with the reason')
    leftovers = [f for f in os.listdir('/dev/shm') if f.startswith('aid-model-')]
    check(not leftovers, 'no decrypted model is left in /dev/shm')

    # ---- the simulator's install rules
    from wsdk.daemon import Engine
    code_c = os.path.join(td, 'lib.c')
    open(code_c, 'w').write(open(os.path.join(ROOT, 'examples', 'prepost_yolov8', 'prepost_yolov8.c')).read())
    lib = os.path.join(td, 'prepost.pc.so')
    subprocess.run([os.environ.get('CC', 'cc'), '-O2', '-fPIC', '-shared', '-I', os.path.join(ROOT, 'include'), '-o', lib, code_c, '-lm'], check=True)
    onnx = os.environ.get('ONNX') or os.path.expanduser('~/novatek-npu/models/yolov8n_384x640.onnx'); real = os.path.exists(onnx)
    if not real:
        onnx = os.path.join(td, 'm.onnx'); open(onnx, 'wb').write(b'not a real model')
    custom = CFG.replace('YOLO', 'CUSTOM')
    unsigned_code = os.path.join(td, pkg.package_name(9, 'Code', 1, 640, 384)); pkg.build(unsigned_code, onnx, custom, LABELS, 'Code', 1, 9, prepost_pc_path=lib)
    signed_code = os.path.join(td, pkg.package_name(10, 'Code', 1, 640, 384)); pkg.build(signed_code, onnx, custom, LABELS, 'Code', 1, 10, prepost_pc_path=lib, sign_key='licence-secret', key_id='cust-01', protect=True)
    inst = os.path.join(td, 'inst'); os.makedirs(inst)
    open_sim = Engine(None, os.path.join(inst, 'a'))
    refused(lambda: open_sim.install(unsigned_code), 'holds program code (prepost.pc.so)', 'unsigned package with a library on a simulator that checks no signatures')
    refused(lambda: open_sim.install(signed_code), 'locked to the licence of cust-01', 'encrypted package on a simulator without the licence')
    lic_sim = Engine(None, os.path.join(inst, 'c'), license_key='licence-secret')
    refused(lambda: lic_sim.install(unsigned_code), 'not signed', 'a simulator with a licence refuses the unsigned package')
    if real:
        dev_sim = Engine(None, os.path.join(inst, 'b'), allow_unsigned_code=True)
        dev_sim.install(unsigned_code); mid = '009_Code_1_640x384'; dev_sim.set_state(mid, True)
        check(dev_sim.models[mid].state == 'running', '--allow-unsigned-code: the unsigned package with a library installs and starts')
        dev_sim.set_state(mid, False)
        lic_sim.install(signed_code); mid = '010_Code_1_640x384'; lic_sim.set_state(mid, True)
        import cv2, glob
        ev = None
        for f in sorted(glob.glob(os.path.join(ROOT, 'data', 'eval', '*.jpg'))):
            lic_sim.models[mid].last_t = 0
            ev = lic_sim.models[mid].step(cv2.imread(f), hash(f) & 0xffff)
            if ev and ev['objects']: break
        check(lic_sim.models[mid].state == 'running' and ev and ev['objects'], f"simulator with the licence: encrypted model and signed library start, {len(ev['objects']) if ev else 0} objects on a photo")
        check(not os.path.exists(os.path.join(inst, 'c', mid, 'model.onnx')), 'the installed package still holds only the encrypted model')
        lic_sim.set_state(mid, False)
    else:
        print('skip install-and-run checks: no real model on this PC')

print(f'{n} checks passed')
