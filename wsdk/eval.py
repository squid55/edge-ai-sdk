"""Compare a package against a float reference on a folder of images.

    python -m wsdk.eval --ref yolov8n.onnx --wpk out/003_Q_1_640x384.wpk --images data/eval

Report: per-class box match rate (IoU>=0.5, same class) of the package against
the reference, mean score delta on matched boxes, missed and extra boxes, mean
latency. Used by the compile service (eval=1) to attach a quantisation report.
"""
import argparse
import glob
import json
import os
import tarfile
import tempfile
import time

import cv2
import numpy as np

from . import pkg
from .backends import open_backend
from .postproc import Pre, load_decoder


def _runner(model_path, cfg, labels, postproc_path):
    be = open_backend('onnx', model_path, cfg); pre = Pre(cfg); dec = load_decoder(cfg, postproc_path)

    def run(img):
        x, geom, size = pre(img); t = time.perf_counter(); out = be.infer(x); ms = (time.perf_counter() - t) * 1e3
        return dec(out, cfg, labels, geom, size), ms
    return run


def iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1]); x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter + 1e-9)


def compare(ref_objs, test_objs, thr=0.5):
    used = set(); matched = []
    for r in ref_objs:
        best, bi = 0, -1
        for i, t in enumerate(test_objs):
            if i in used or t['class'] != r['class']:
                continue
            v = iou(r['box'], t['box'])
            if v > best:
                best, bi = v, i
        if best >= thr:
            used.add(bi); matched.append((r, test_objs[bi], best))
    return matched, len(ref_objs) - len(matched), len(test_objs) - len(matched)


def tally(pairs, ms_ref=(), ms_test=()):
    """pairs: [(reference objects, test objects)] per image -> the report the verdict is made from."""
    tot_ref = tot_match = tot_miss = tot_extra = 0; dscore = []; ious = []; per_class = {}
    for ro, to in pairs:
        m, miss, extra = compare(ro, to)
        tot_ref += len(ro); tot_match += len(m); tot_miss += miss; tot_extra += extra
        for r, t, v in m:
            dscore.append(t['score'] - r['score']); ious.append(v)
            c = per_class.setdefault(r['label'], {'ref': 0, 'matched': 0}); c['matched'] += 1
        for r in ro:
            per_class.setdefault(r['label'], {'ref': 0, 'matched': 0})['ref'] += 1
    return {
        'images': len(pairs), 'ref_boxes': tot_ref, 'matched': tot_match, 'missed': tot_miss, 'extra': tot_extra,
        'match_rate': round(tot_match / tot_ref, 4) if tot_ref else None,
        'mean_iou': round(float(np.mean(ious)), 4) if ious else None,
        'mean_score_delta': round(float(np.mean(dscore)), 4) if dscore else None,
        'ref_ms': round(float(np.mean(ms_ref)), 1) if len(ms_ref) else None,
        'test_ms': round(float(np.mean(ms_test)), 1) if len(ms_test) else None,
        'per_class': {k: {**v, 'rate': round(v['matched'] / v['ref'], 3) if v['ref'] else None} for k, v in per_class.items()},
    }


def evaluate(ref_onnx, wpk_dir, images, limit=200):
    loaded = pkg.Loaded(wpk_dir)
    ref = _runner(ref_onnx, loaded.cfg, loaded.labels, loaded.postproc_path)
    test = _runner(loaded.model_path, loaded.cfg, loaded.labels, loaded.postproc_path)
    files = sorted(glob.glob(os.path.join(images, '*.jpg')) + glob.glob(os.path.join(images, '*.png')))[:limit]
    pairs = []; ms_ref = []; ms_test = []
    for f in files:
        img = cv2.imread(f)
        if img is None:
            continue
        ro, mr = ref(img); to, mt = test(img); ms_ref.append(mr); ms_test.append(mt); pairs.append((ro, to))
    r = tally(pairs, ms_ref, ms_test); r['images'] = len(files)
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ref', required=True, help='float ONNX reference')
    ap.add_argument('--wpk', required=True)
    ap.add_argument('--images', required=True)
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as td:
        d, _ = pkg.extract(a.wpk, td)
        r = evaluate(a.ref, d, a.images)
    print(json.dumps(r, indent=1, ensure_ascii=False))


if __name__ == '__main__':
    main()
