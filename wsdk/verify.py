"""Compare what a camera detected with what the original model detects on this PC, on the same images.

    wisecon verify --onnx best.onnx --images photos/ --results from_camera/

The package verdict made by `wisecon make` is about the conversion on this PC. A model converted for a camera
processor can only be judged by running it there. Run it on the camera over a folder of images, bring the
results back, and this gives the same PASS / WARN / FAIL from the same rule.

Results: one file per image, named like the image (door.jpg -> door.json or door.txt).
  .json  {"detections": [{"box": [x1, y1, x2, y2], "score": 0.88, "class": 0}]}   boxes in pixels of the image,
         or {"objects": [...]} with boxes as fractions 0..1 (what the camera's /api/models/<id>/objects gives)
  .txt   the table the camera vendor's sample prints:  | 5 | bus | 89.9% | 195 | 327 | 509 | 520 |
"""
import argparse
import glob
import json
import os
import re
import sys

ROW = re.compile(r'\|\s*(\d+)\s*\|\s*([^|]+?)\s*\|\s*([\d.]+)%\s*\|\s*(-?[\d.]+)\s*\|\s*(-?[\d.]+)\s*\|\s*(-?[\d.]+)\s*\|\s*(-?[\d.]+)\s*\|')


def read_result(path, iw, ih, labels):
    """One result file -> objects with boxes as fractions of the image, the form the PC reference uses."""
    def obj(box, score, cls, pixels):
        if pixels: box = [box[0] / iw, box[1] / ih, box[2] / iw, box[3] / ih]
        cls = int(cls)
        return {'box': [min(1.0, max(0.0, float(v))) for v in box], 'score': float(score), 'class': cls, 'label': labels[cls] if cls < len(labels) else str(cls)}
    text = open(path, encoding='utf-8', errors='replace').read()
    if path.endswith('.json'):
        d = json.loads(text)
        if isinstance(d, dict) and 'objects' in d:
            return [obj(o['box'], o.get('score', 0), o.get('class', 0), max(o['box']) > 1.5) for o in d['objects']]
        rows = d['detections'] if isinstance(d, dict) else d
        return [obj(o['box'], o.get('score', 0), o.get('class', 0), True) for o in rows]
    return [obj([float(m.group(i)) for i in (4, 5, 6, 7)], float(m.group(3)) / 100, m.group(1), True) for m in ROW.finditer(text)]


def verify(onnx_bytes, labels, cfg_text, images, results, limit=500):
    import tempfile
    import cv2
    from . import pkg
    from .eval import _runner, tally
    cfg = pkg.parse_cfg(cfg_text)
    files = sorted(glob.glob(os.path.join(images, '*.jpg')) + glob.glob(os.path.join(images, '*.png')))[:limit]
    found = {os.path.splitext(os.path.basename(p))[0]: p for p in sorted(glob.glob(os.path.join(results, '*'))) if p.endswith(('.json', '.txt', '.log'))} \
        if os.path.isdir(results) else {os.path.splitext(os.path.basename(files[0]))[0]: results} if len(files) == 1 else {}
    with tempfile.TemporaryDirectory() as td:
        mp = os.path.join(td, 'model.onnx'); open(mp, 'wb').write(onnx_bytes)
        ref = _runner(mp, cfg, labels, None)
        pairs = []; missing = []
        for f in files:
            stem = os.path.splitext(os.path.basename(f))[0]
            img = cv2.imread(f)
            if img is None: continue
            if stem not in found: missing.append(os.path.basename(f)); continue
            ro, _ = ref(img)
            pairs.append((ro, read_result(found[stem], img.shape[1], img.shape[0], labels)))
    r = tally(pairs)
    r['no_result'] = missing; r['results_found'] = len(found)
    return r


def judge(r):
    """The same thresholds as the package verdict, with reasons that fit a camera result."""
    m, i = r['match_rate'], r['mean_iou'] or 0
    if m is None:
        return {'level': 'FAIL', 'reason': 'the original model found nothing in these images, so there is nothing to compare (use images that contain your objects)'}
    if m >= 0.9 and i >= 0.9:
        return {'level': 'PASS', 'reason': f'box match {m:.0%}, IoU {i:.2f}'}
    if m >= 0.9:
        return {'level': 'WARN', 'reason': f'box match {m:.0%}, IoU {i:.2f}: the objects are found, the boxes sit a little differently'}
    if m >= 0.75:
        return {'level': 'WARN', 'reason': f'box match {m:.0%}, IoU {i:.2f}: some objects are missed on the camera'}
    return {'level': 'FAIL', 'reason': f'box match {m:.0%}: the camera does not give this model\'s result. Check the conversion, the colour order of the input and the settings file'}


def main():
    from . import compile as C, ptexport
    from .compile_server import CompileError
    ap = argparse.ArgumentParser(prog='wisecon verify', description=__doc__.split('\n\n')[0])
    ap.add_argument('--onnx', '--model', dest='onnx', required=True, help='the original model, .onnx or .pt')
    ap.add_argument('--images', required=True, help='the images that were run on the camera')
    ap.add_argument('--results', required=True, help='folder with one result file per image (.json or .txt), or one file for one image')
    ap.add_argument('--labels'); ap.add_argument('--cfg', default=C.DEFAULT_CFG); ap.add_argument('--json', action='store_true', help='print the report as JSON')
    a = ap.parse_args()
    for what, p, isdir in (('model file (--onnx)', a.onnx, False), ('images folder (--images)', a.images, True), ('results (--results)', a.results, None)):
        if (isdir and not os.path.isdir(p)) or (isdir is False and not os.path.isfile(p)) or (isdir is None and not os.path.exists(p)):
            C.box('Failed: ' + ('folder' if isdir else 'file') + ' not found', [f'Why     {what}: {p}', f'Fix     Check the path. The current folder is {C.short(os.getcwd())}'], C.BAD); return 2
    try:
        onnx_bytes, labels_b, info = ptexport.prepare(open(a.onnx, 'rb').read(), open(a.labels, 'rb').read() if a.labels else None,
                                                      open(a.cfg, encoding='utf-8').read(), cfg_auto=a.cfg == C.DEFAULT_CFG)
        labels = [l.strip() for l in labels_b.decode().splitlines() if l.strip()]
        r = verify(onnx_bytes, labels, info['cfg'].decode(), a.images, a.results)
    except CompileError as e:
        C.box('Failed: ' + e.body['what'], ['Why     ' + e.body['why'], 'Fix     ' + e.body['fix']], C.BAD); return 2
    if not r['images']:
        C.box('Failed: no result matches an image', [f"Why     {r['results_found']} result file(s) in {C.short(a.results)}, none named like an image in {C.short(a.images)}",
                                                    'Fix     Name each result like its image: door.jpg -> door.json or door.txt'], C.BAD); return 2
    v = judge(r); lvl = v['level']
    if a.json:
        print(json.dumps({'verdict': v, 'report': r}, indent=1)); return 1 if lvl == 'FAIL' else 0
    worst = sorted(((k, c) for k, c in r['per_class'].items() if c['ref'] and c['rate'] < 0.9), key=lambda kc: kc[1]['rate'])[:3]
    lines = [f"Verdict {lvl}: {v['reason']}",
             f"{r['images']} images, {r['ref_boxes']} objects on this PC, {r['matched']} found by the camera in the same place, {r['missed']} missed, {r['extra']} extra"]
    if r['mean_score_delta'] is not None: lines.append(f"Scores on the camera are {r['mean_score_delta']:+.2f} against this PC on average")
    lines += [C.WARN(f"Note  class {k}: {c['matched']} of {c['ref']} found") for k, c in worst]
    if r['ref_boxes'] and r['extra'] > 0.2 * r['ref_boxes']: lines.append(C.WARN(f"Note  the camera reports {r['extra']} objects this PC does not. Check that the score threshold is the same on both"))
    if r['no_result']: lines.append(C.WARN(f"Note  {len(r['no_result'])} image(s) have no result file and were left out: {', '.join(r['no_result'][:3])}" + (' ...' if len(r['no_result']) > 3 else '')))
    C.box({'PASS': 'The camera agrees with this PC', 'WARN': 'The camera mostly agrees, check the note', 'FAIL': 'The camera does not agree with this PC'}[lvl], lines,
          {'PASS': C.OK, 'WARN': C.WARN, 'FAIL': C.BAD}[lvl])
    return 1 if lvl == 'FAIL' else 0


if __name__ == '__main__':
    sys.exit(main())
