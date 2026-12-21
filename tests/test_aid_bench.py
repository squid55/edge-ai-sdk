"""The C camera daemon's timing report (aid --bench): every frame split into stages, with the median, the 95th
percentile and the worst case, memory, missed frames, the library's time budget and hints in plain words.
Needs cc and make. Linux only.
    python tests/test_aid_bench.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INC = os.path.join(ROOT, 'include'); CAM = os.path.join(ROOT, 'camera')
EX = os.path.join(ROOT, 'examples', 'prepost_yolov8', 'prepost_yolov8.c')
FIX = os.path.join(ROOT, 'tests', 'fixtures', 'pkgdir')
CC = os.environ.get('CC', 'cc')
n = 0


def check(cond, msg):
    global n; n += 1
    if not cond:
        print('FAIL', msg); sys.exit(1)
    print('ok  ', msg)


def package(td, name, fps, lib=None):
    d = os.path.join(td, name, 'pkg'); os.makedirs(os.path.dirname(d)); shutil.copytree(FIX, d)
    cfg = open(os.path.join(d, 'model.cfg')).read().replace('FPS=10', f'FPS={fps}')
    if lib:
        cfg = cfg.replace('OPERATION=YOLO', 'OPERATION=CUSTOM'); shutil.copy(lib, os.path.join(d, 'prepost.so'))
    open(os.path.join(d, 'model.cfg'), 'w').write(cfg)
    return d


def bench(pkgdir, frames, *args, env=None):
    """Returns (exit code, the report, the table a person reads, the event lines)."""
    out = os.path.join(os.path.dirname(pkgdir), 'bench.json')
    p = subprocess.run([os.path.join(CAM, 'aid'), '--backend', 'mock', '--ctl', os.path.join(os.path.dirname(pkgdir), 'ctl'), '--bench', str(frames), '--bench-out', out, *args, '--load', pkgdir],
                       capture_output=True, text=True, timeout=60, env={**os.environ, **(env or {})})
    res = [json.loads(l[7:]) for l in p.stdout.splitlines() if l.startswith('RESULT ')]
    events = [json.loads(l) for l in p.stdout.splitlines() if l.startswith('{"model"')]
    return p.returncode, (res[-1] if res else None), p.stderr, events, out


subprocess.run(['make', '-C', CAM], check=True, capture_output=True)
with tempfile.TemporaryDirectory() as td:
    # ---- built-in decoder
    rc, r, table, ev, out = bench(package(td, 'plain', 50), 30)
    st = r['stages']
    check(rc == 0 and r['frames'] == 30 and len(ev) == 30 and list(st) == ['frame', 'pre', 'infer', 'post', 'handoff', 'emit', 'total'], '30 frames measured, split into frame, pre, infer, post, handoff, emit, total')
    check(all(s['p50'] <= s['p95'] <= s['max'] for s in st.values()), 'each stage: median <= 95th percentile <= worst')
    check(abs(sum(st[k]['share'] for k in ('frame', 'pre', 'infer', 'post', 'emit')) - 100) < 3 and st['total']['share'] == 100, 'the shares of the stages add up to the whole frame')
    check(r['missed'] <= 3 and 30 < r['fps'] < 55 and r['max_fps'] > r['fps'], f"keeps the 50 fps asked ({r['fps']}), and says how fast it could go back to back")
    check(r['memory_kb']['daemon_peak'] > 500 and 'library' not in r, 'peak memory of the daemon; no library section without a library')
    check(all(k in r for k in ('infer_ms_p50', 'fps', 'objects_per_frame', 'events')) and r['objects_per_frame'] == 2, 'carries the keys tests/perf_gate.py compares')
    check('pre_ms' in ev[0] and 'post_ms' in ev[0] and 'infer_ms' in ev[0], 'every event line carries its own pre, infer and post time')
    saved = json.loads(open(out).read())
    check({k: v for k, v in saved.items() if k != 'memory_kb'} == {k: v for k, v in r.items() if k != 'memory_kb'}, '--bench-out writes the same report to a file')
    check('median' in table and 'total' in table and 'mock backend' in table, 'a table for a person on stderr, with the note that the mock backend is not a camera')
    base = os.path.join(td, 'base.json'); resf = os.path.join(td, 'res.txt'); open(resf, 'w').write('RESULT ' + json.dumps(r) + '\n')
    gate = [sys.executable, os.path.join(ROOT, 'tests', 'perf_gate.py'), resf, base]
    check(subprocess.run(gate + ['--update'], capture_output=True).returncode == 0 and subprocess.run(gate, capture_output=True).returncode == 0, 'tests/perf_gate.py takes the report as a baseline and passes it against itself')

    # ---- a slow NPU
    rc, r, table, ev, _ = bench(package(td, 'slow', 10), 12, env={'AID_MOCK_DELAY_MS': '30'})
    check(r['stages']['infer']['p50'] >= 30 and r['stages']['infer']['share'] > 90 and r['missed'] == 0, f"30 ms model at 10 fps: infer is {r['stages']['infer']['share']}% of the frame, nothing missed")
    check(not any('does not keep' in h or 'Post-processing' in h for h in r['hints']), 'no warning when the camera keeps up')
    rc, r, table, ev, _ = bench(package(td, 'tooslow', 20), 12, env={'AID_MOCK_DELAY_MS': '120'})
    check(r['missed'] >= 10 and r['fps'] < 10 and any('does not keep FPS=20' in h and '(infer)' in h for h in r['hints']),
          f"120 ms model at 20 fps: {r['fps']} fps reached, {r['missed']} frames missed, the hint names infer as the stage to shorten")

    # ---- a vendor library
    def cc(outp, *flags):
        subprocess.run([CC, '-O2', '-std=gnu99', '-fPIC', '-fvisibility=hidden', '-I', INC, '-shared', '-o', outp, EX, '-lm', *flags], check=True)
    lib = os.path.join(td, 'ok.so'); cc(lib)
    rc, r, table, ev, _ = bench(package(td, 'lib', 50, lib), 30)
    check(rc == 0 and r['library']['budget_ms'] == 200 and 0 <= r['library']['post_p95_pct'] < 50 and r['memory_kb']['library_peak'] > 100,
          f"own library: uses {r['library']['post_p95_pct']}% of the 200 ms budget, its process's peak memory is reported")
    check(0 < r['stages']['handoff']['p50'] <= r['stages']['post']['p50'], 'handoff (passing data to the library process) is measured and is part of post')
    check('own library (post)' in table and 'time budget' in table, 'the table says which decoder ran and shows the budget')

    # the example with 30 ms of extra work in wpp_postprocess: the example is built with its function renamed, a wrapper takes the name
    slow = os.path.join(td, 'slowlib.c'); obj = os.path.join(td, 'ex.o'); slib = os.path.join(td, 'slow.so')
    open(slow, 'w').write(r"""#include <time.h>
#include "wisecon_prepost.h"
int real_post(wpp_ctx *c, const wpp_tensor *t, int32_t nt, const wpp_geometry *g, wpp_object *o, int32_t mo, int32_t *n);
WPP_EXPORT int wpp_postprocess(wpp_ctx *c, const wpp_tensor *t, int32_t nt, const wpp_geometry *g, wpp_object *o, int32_t mo, int32_t *n) {
    struct timespec a, b; clock_gettime(CLOCK_MONOTONIC, &a);
    do clock_gettime(CLOCK_MONOTONIC, &b); while ((b.tv_sec - a.tv_sec) * 1000 + (b.tv_nsec - a.tv_nsec) / 1000000 < 30);
    return real_post(c, t, nt, g, o, mo, n);
}
""")
    subprocess.run([CC, '-O2', '-std=gnu99', '-fPIC', '-fvisibility=hidden', '-I', INC, '-Dwpp_postprocess=real_post', '-c', '-o', obj, EX], check=True)
    subprocess.run([CC, '-O2', '-std=gnu99', '-fPIC', '-fvisibility=hidden', '-I', INC, '-shared', '-o', slib, slow, obj, '-lm'], check=True)
    rc, r, table, ev, _ = bench(package(td, 'slowlib', 10, slib), 12, '--prepost-budget-ms', '55')
    check(rc == 0 and r['stages']['post']['p50'] >= 20 and r['stages']['handoff']['p50'] < 5 and any('Post-processing takes' in h for h in r['hints']),
          f"library with 30 ms of work: post {r['stages']['post']['p50']} ms, of which handoff {r['stages']['handoff']['p50']} ms, and the hint says post-processing dominates")
    check(r['library']['post_p95_pct'] > 50 and any('of its 55 ms budget' in h for h in r['hints']), f"it uses {r['library']['post_p95_pct']}% of a 55 ms budget: warned before the model would be stopped")
    rc, r, table, ev, _ = bench(package(td, 'overbudget', 10, slib), 12, '--prepost-budget-ms', '10')
    check(rc == 1 and r is None, 'a library that passes its budget: the bench ends with an error instead of a report')

    pre = os.path.join(td, 'pre.so'); cc(pre, '-DWPP_EXAMPLE_PREPROCESS')
    rc, r, table, ev, _ = bench(package(td, 'pre', 10, pre), 8)
    check(rc == 0 and r['library']['preprocess'] is True and r['stages']['pre']['p50'] > 0.2 and 'own library (pre + post)' in table,
          f"library that also pre-processes: pre is {r['stages']['pre']['p50']} ms for a 1280x720 frame")

    # ---- a running daemon answers on its control file
    d = package(td, 'live', 50); ctl = os.path.join(td, 'live', 'ctl')
    p = subprocess.Popen([os.path.join(CAM, 'aid'), '--backend', 'mock', '--ctl', ctl, '--load', d], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    time.sleep(1.0)
    with open(ctl, 'w') as f: f.write('stats pkg\nlist\nquit\n')
    outp = p.communicate(timeout=10)[0].splitlines()
    stats = [json.loads(l) for l in outp if l.startswith('{"stats"')]; lst = [json.loads(l) for l in outp if l.startswith('{"models"')]
    check(stats and stats[0]['stats']['frames'] > 20 and lst and lst[0]['models'][0]['stats']['stages']['total']['p50'] > 0, "a running daemon gives the same report on 'stats <id>' and inside 'list'")

print(f'{n} checks passed')
