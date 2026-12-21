"""Checks for the vendor pre/post-processing library (include/wisecon_prepost.h): the example builds, the rules for
the two builds, the package carries them, and the example decodes box for box like the built-in YOLO decoder.
Needs a C compiler (cc). The last part runs only when a real model and images are on this PC.
    python tests/test_prepost.py
"""
import glob
import os
import subprocess
import sys
import tempfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from wsdk import pkg, prepost                                   # noqa: E402
from wsdk.postproc import Pre, decode_yolo, open_processing     # noqa: E402

EX = os.path.join(ROOT, 'examples', 'prepost_yolov8', 'prepost_yolov8.c')
INC = os.path.join(ROOT, 'include')
CC = os.environ.get('CC', 'cc')
LABELS = ['person', 'car', 'truck']
CFG_TEXT = "OPERATION=CUSTOM\nWIDTH=64\nHEIGHT=32\nCONF_TH=0.3\nIOU_TH=0.5\nC001_TH=60\nMAX_OBJECTS=20\n"
n = 0


def check(cond, msg):
    global n; n += 1
    if not cond:
        print('FAIL', msg); sys.exit(1)
    print('ok  ', msg)


def cc(out, src, *flags):
    subprocess.run([CC, '-O2', '-Wall', '-Wextra', '-Werror', '-std=c99', '-fPIC', '-fvisibility=hidden', '-I', INC, '-shared', '-o', out, src, '-lm', *flags], check=True)
    return out


def refused(fn, needle, msg):
    try:
        fn()
    except ValueError as e:
        check(needle in str(e), f'{msg}: "{str(e)[:70]}"')
    else:
        check(False, msg + ' must be refused')


def same(a, b, tol=2e-4):
    return len(a) == len(b) and all(x['class'] == y['class'] and x['label'] == y['label'] and abs(x['score'] - y['score']) <= tol
                                    and max(abs(p - q) for p, q in zip(x['box'], y['box'])) <= tol for x, y in zip(a, b))


with tempfile.TemporaryDirectory() as td:
    lib = cc(os.path.join(td, 'prepost.pc.so'), EX)
    lib_pre = cc(os.path.join(td, 'with_pre.so'), EX, '-DWPP_EXAMPLE_PREPROCESS')
    check(os.path.getsize(lib) > 0, 'example library builds with -Wall -Wextra -Werror, C99')
    subprocess.run(['c++', '-std=c++11', '-fsyntax-only', '-x', 'c++', '-I', INC, os.path.join(INC, 'wisecon_prepost.h')], check=True)
    check(True, 'header is valid C++ too')
    i = prepost.inspect(lib)
    check(not i['missing'] and i['machine'] == prepost.HOST_MACHINE, f"inspect: built for this PC ({i['machine_name']}), all four functions exported")

    # ---- rules for the two builds
    check(prepost.check_files('pc', None, None) is None, 'no library: nothing to check')
    check(prepost.check_files('pc', None, lib) == {'pc': i['machine_name']}, 'PC package with the PC build is accepted')
    refused(lambda: prepost.check_files('nt98566', lib, None), 'PC build of the library is missing', 'camera build without the PC build')
    refused(lambda: prepost.check_files('nt98566', None, lib), 'camera build of the library is missing', 'camera package without the camera build')
    refused(lambda: prepost.check_files('nt98566', lib, lib), 'built for a PC', 'a PC build passed as the camera build')
    refused(lambda: prepost.check_files('pc', lib, lib), 'Leave --prepost out', 'camera build given for a PC package')
    txt = os.path.join(td, 'notlib.so'); open(txt, 'w').write('def decode(): pass\n')
    refused(lambda: prepost.check_files('pc', None, txt), 'not a shared library', 'a text file')
    half_c = os.path.join(td, 'half.c'); open(half_c, 'w').write('#include "wisecon_prepost.h"\nWPP_EXPORT uint32_t wpp_abi_version(void) { return WPP_ABI_VERSION; }\n')
    half = cc(os.path.join(td, 'half.so'), half_c)
    refused(lambda: prepost.check_files('pc', None, half), 'does not export wpp_create', 'a library with functions missing')
    old_c = os.path.join(td, 'old.c'); open(old_c, 'w').write(open(EX).read().replace('return WPP_ABI_VERSION;', 'return 2;'))
    old = cc(os.path.join(td, 'old.so'), old_c)
    cfg = pkg.parse_cfg(CFG_TEXT)
    refused(lambda: prepost.Plugin(old, cfg, LABELS), 'interface version 2', 'a library built for another interface version')

    # ---- decode: the example against the built-in decoder, on a made-up head
    rng = np.random.default_rng(7)
    N, nc = 400, len(LABELS)
    head = np.zeros((1, 4 + nc, N), np.float32)
    head[0, 0] = rng.uniform(0, 64, N); head[0, 1] = rng.uniform(0, 32, N)
    head[0, 2] = rng.uniform(4, 30, N); head[0, 3] = rng.uniform(4, 20, N)
    head[0, 4:] = rng.uniform(0, 1, (nc, N)) ** 4                       # most scores low, a few high
    head[0, :4, :40] = head[0, :4, 40:80] + rng.normal(0, 0.5, (4, 40)).astype(np.float32)   # near-duplicates for the suppression step
    head[0, 4:, :40] = head[0, 4:, 40:80] * 0.97
    frame = np.zeros((480, 800, 3), np.uint8)
    _, geom, size = Pre(cfg)(frame)
    want = decode_yolo([head], cfg, LABELS, geom, size)
    logs = []
    p = prepost.Plugin(lib, cfg, LABELS, log=lambda lv, m: logs.append(m))
    check(p.vendor == 'Wisecon example' and not p.has_pre and p.max_objects == 20, 'library loads: vendor, no wpp_preprocess, MAX_OBJECTS from model.cfg')
    check(any('3 classes' in m for m in logs), 'the library\'s log line reaches the tool')
    got = p.decode([head], cfg, LABELS, geom, size)
    check(len(want) >= 5 and same(got, want), f'joined head: {len(got)} objects, the same as the built-in decoder')
    check(all(o['class'] != 1 or o['score'] >= 0.6 for o in got) and any(o['class'] == 1 for o in got), 'per-class threshold C001_TH is applied')
    tied = head.copy(); tied[0, 4:] = np.round(tied[0, 4:] * 8) / 8        # INT8-like scores: many candidates share a value
    tw = decode_yolo([tied], cfg, LABELS, geom, size)
    check(len({o['score'] for o in tw}) < len(tw) and same(p.decode([tied], cfg, LABELS, geom, size), tw), f'equal scores ({len(tw)} objects, {len({o["score"] for o in tw})} distinct): the same boxes in the same order')
    boxes, scores = head[:, :4].copy(), head[:, 4:].copy()
    check(same(p.decode([scores, boxes], cfg, LABELS, geom, size), want), 'two outputs (scores, boxes): the same result')
    check(same(p.decode([boxes, scores], cfg, LABELS, geom, size), want), 'two outputs (boxes, scores): the same result')
    check(p.decode([np.zeros((1, 4 + nc, 50), np.float32)], cfg, LABELS, geom, size) == [], 'nothing above the threshold: an empty list')
    refused(lambda: p.decode([np.zeros((1, 9, 50), np.float32)], cfg, LABELS, geom, size), 'head rows differ', 'a head for another class count, with the library\'s own message')
    cfg5 = dict(cfg, MAX_OBJECTS='5'); p5 = prepost.Plugin(lib, cfg5, LABELS)
    check(same(p5.decode([head], cfg5, LABELS, geom, size), decode_yolo([head], cfg5, LABELS, geom, size)) and len(p5.decode([head], cfg5, LABELS, geom, size)) == 5, 'MAX_OBJECTS=5 is honoured')
    p.close(); p.close(); p5.close()
    check(True, 'close twice is harmless')

    # ---- preprocess: the example letterbox against the built-in one
    q = prepost.Plugin(lib_pre, cfg, LABELS)
    check(q.has_pre, 'library built with -DWPP_EXAMPLE_PREPROCESS exports wpp_preprocess')
    yy, xx = np.mgrid[0:480, 0:800]
    pic = np.stack([xx * 255 // 799, yy * 255 // 479, (xx + yy) * 255 // 1278], -1).astype(np.uint8)   # smooth gradients, channels differ
    x_ref, g_ref, s_ref = Pre(cfg)(pic)
    x, g, s = q.pre(pic)
    check(x.shape == x_ref.shape == (1, 3, 32, 64) and x.dtype == np.float32, 'model input has the shape and type of the built-in step')
    check(np.allclose(g, g_ref, atol=1e-5) and s == s_ref, f'geometry matches the built-in letterbox: {tuple(round(float(v), 4) for v in g)}')
    check(float(np.abs(x - x_ref).mean()) < 0.02, f'pixels match the built-in step (mean difference {float(np.abs(x - x_ref).mean()):.4f} of 1.0; nearest against bilinear)')
    cfg_bgr = dict(cfg, INPUT_FORMAT='BGR'); qb = prepost.Plugin(lib_pre, cfg_bgr, LABELS)
    check(float(np.abs(qb.pre(pic)[0] - Pre(cfg_bgr)(pic)[0]).mean()) < 0.02, 'INPUT_FORMAT=BGR: channel order follows the settings')
    q.close(); qb.close()

    # ---- the package carries the library
    model = os.path.join(td, 'm.onnx'); open(model, 'wb').write(b'fake')
    out = os.path.join(td, pkg.package_name(4, 'Own', 1, 64, 32))
    m = pkg.build(out, model, CFG_TEXT, LABELS, 'Own', 1, 4, prepost_pc_path=lib, sign_key='k1')
    check('prepost.pc.so' in m['files'] and 'prepost.so' not in m['files'] and m['prepost'] == {'abi': 1}, 'PC package lists prepost.pc.so, hashed and signed with the rest')
    refused(lambda: pkg.build(out + 'x', model, CFG_TEXT.replace('CUSTOM', 'YOLO'), LABELS, 'Own', 1, 4, prepost_pc_path=lib), 'OPERATION=CUSTOM', 'a library with OPERATION=YOLO')
    refused(lambda: pkg.build(out + 'x', model.replace('.onnx', '.bin'), CFG_TEXT, LABELS, 'Own', 1, 4, backend='vendor_ai', target='nt98566', prepost_pc_path=lib),
            'camera build of the library is missing', 'pkg.build for a camera without prepost.so')
    d, _ = pkg.extract(out, td, key='k1')
    L = pkg.Loaded(d)
    check(L.prepost_pc_path and L.prepost_pc_path.endswith('prepost.pc.so') and L.prepost_path is None, 'installed package: the PC build is found')
    pre, dec, close = open_processing(L)
    check(isinstance(pre, Pre) and same(dec([head], L.cfg, L.labels, geom, size), want), 'open_processing: built-in resize, the library\'s decode')
    close()
    os.remove(L.prepost_pc_path); L2 = pkg.Loaded(d)
    refused(lambda: open_processing(L2), 'needs a pre/post-processing library', 'OPERATION=CUSTOM with no library on this PC')

    # ---- a real model, when there is one on this PC
    onnx_path = os.environ.get('ONNX') or os.path.expanduser('~/novatek-npu/models/yolov8n_384x640.onnx')
    images = sorted(glob.glob(os.path.join(ROOT, 'data', 'eval', '*.jpg')))[:12]
    if os.path.exists(onnx_path) and images:
        import cv2
        from wsdk.backends import open_backend
        rcfg_text = open(os.path.join(ROOT, 'examples', 'yolov8n_coco.cfg')).read()
        rcfg = pkg.parse_cfg(rcfg_text); rlabels = [l.strip() for l in open(os.path.join(ROOT, 'examples', 'coco_labels.txt')) if l.strip()]
        be = open_backend('onnx', onnx_path, rcfg); rp = prepost.Plugin(lib, rcfg, rlabels); rpre = Pre(rcfg)
        total = 0; ok = True
        for f in images:
            xi, gi, si = rpre(cv2.imread(f)); outs = be.infer(xi)
            a = decode_yolo(outs, rcfg, rlabels, gi, si); b = rp.decode(outs, rcfg, rlabels, gi, si)
            total += len(a); ok = ok and same(a, b)
        check(ok and total > 0, f'YOLOv8n on {len(images)} photos: {total} objects, the library and the built-in decoder agree on every one')
        rp.close()
    else:
        print('skip real-model comparison: no model or images on this PC')

print(f'{n} checks passed')
