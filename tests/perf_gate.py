"""Fail if a board_smoke result is worse than the stored baseline.
    python tests/perf_gate.py board-result.txt tests/baselines/nt98566.json [--update]
Baseline keys: infer_ms_p50 (+20% allowed), fps (-15% allowed), objects_per_frame (-20% allowed), events (>0).
"""
import json
import sys

res_file, base_file = sys.argv[1], sys.argv[2]
res = [json.loads(l[7:]) for l in open(res_file) if l.startswith('RESULT ')][-1]
if '--update' in sys.argv:
    json.dump(res, open(base_file, 'w'), indent=1); print('baseline written', base_file); sys.exit(0)
base = json.load(open(base_file))
fails = []
if res['events'] == 0:
    fails.append('no events')
if base.get('infer_ms_p50') and res['infer_ms_p50'] > base['infer_ms_p50'] * 1.20:
    fails.append(f"infer p50 {res['infer_ms_p50']} > {base['infer_ms_p50']}*1.2")
if base.get('fps') and res['fps'] < base['fps'] * 0.85:
    fails.append(f"fps {res['fps']} < {base['fps']}*0.85")
if base.get('objects_per_frame') and res['objects_per_frame'] is not None and res['objects_per_frame'] < base['objects_per_frame'] * 0.80:
    fails.append(f"objects/frame {res['objects_per_frame']} < {base['objects_per_frame']}*0.8")
if not res.get('health', True):
    fails.append('health not ok')
print('baseline', base); print('result  ', res)
if fails:
    print('PERF GATE FAIL:', '; '.join(fails)); sys.exit(1)
print('PERF GATE OK')
