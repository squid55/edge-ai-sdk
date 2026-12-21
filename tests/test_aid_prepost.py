"""The C camera daemon running a vendor library (prepost.so) in its helper process: the same objects as the
built-in decoder, and a library that hangs, crashes or breaks the rules stops its own slot only.
Needs cc and make. Linux only.
    python tests/test_aid_prepost.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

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


def cc(out, src, *flags):
    subprocess.run([CC, '-O2', '-Wall', '-std=gnu99', '-fPIC', '-fvisibility=hidden', '-I', INC, '-shared', '-o', out, src, '-lm', *flags], check=True)


def run(pkgdir, *args, env=None, timeout=20):
    """One inference. Returns (exit code, JSON lines on stdout, stderr)."""
    ctl = os.path.join(os.path.dirname(pkgdir), 'ctl')
    p = subprocess.run([os.path.join(CAM, 'aid'), '--backend', 'mock', '--ctl', ctl, '--once', *args, '--load', pkgdir],
                       capture_output=True, text=True, timeout=timeout, env={**os.environ, **(env or {})})
    lines = []
    for l in p.stdout.splitlines():
        try:
            lines.append(json.loads(l))
        except ValueError:
            lines.append({'not_json': l})
    return p.returncode, lines, p.stderr


def objs(lines):
    return next((l['objects'] for l in lines if 'objects' in l), None)


def package(td, name, lib=None, op='CUSTOM'):
    d = os.path.join(td, name, 'pkg'); os.makedirs(os.path.dirname(d)); shutil.copytree(FIX, d)
    cfg = open(os.path.join(d, 'model.cfg')).read().replace('OPERATION=YOLO', 'OPERATION=' + op)
    open(os.path.join(d, 'model.cfg'), 'w').write(cfg)
    if lib:
        shutil.copy(lib, os.path.join(d, 'prepost.so'))
    return d


# a library that breaks one rule per build; everything else is the working example
BAD = r'''
#define _GNU_SOURCE
#include "wisecon_prepost.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <signal.h>
#include <fcntl.h>
#include <sys/socket.h>
#include <netinet/in.h>
struct wpp_ctx { int x; };
WPP_EXPORT uint32_t wpp_abi_version(void) { return WPP_ABI_VERSION; }
WPP_EXPORT int wpp_create(const wpp_config *c, wpp_info *i, wpp_ctx **ctx) {
    (void)c; i->struct_size = sizeof *i; i->vendor = "bad \"vendor\""; i->version = "0"; i->flags = 0; i->max_objects = 8;
#ifdef FAIL_CREATE
    c->log(c->log_ctx, WPP_LOG_ERROR, "X_ANCHORS is missing in model.cfg"); *ctx = 0; return WPP_E_CONFIG;
#endif
    *ctx = calloc(1, sizeof **ctx); return WPP_OK; }
WPP_EXPORT void wpp_destroy(wpp_ctx *c) { free(c); }
static void one(wpp_object *o, float score, int cls) { memset(o, 0, sizeof *o); o->x1 = 0.1f; o->y1 = 0.1f; o->x2 = 0.2f; o->y2 = 0.2f; o->score = score; o->class_id = cls; o->track_id = -1; }
WPP_EXPORT int wpp_postprocess(wpp_ctx *c, const wpp_tensor *t, int32_t nt, const wpp_geometry *g, wpp_object *o, int32_t max, int32_t *n) {
    (void)c; (void)t; (void)nt; (void)g; (void)max; *n = 0;
#ifdef HANG
    for (;;) { }
#endif
#ifdef CRASH
    volatile int *p = 0; *p = 1;
#endif
#ifdef CHATTY
    printf("{\"model\":\"fake\",\"objects\":[]}\n"); fflush(stdout);
#endif
#ifdef TOO_MANY
    *n = 1000; return WPP_OK;
#endif
#ifdef BREAK_RULES          /* each attempt that SUCCEEDS is reported as an object; a clean run reports none */
    int k = 0;
    if (socket(AF_INET, SOCK_STREAM, 0) >= 0) one(&o[k++], 0.91f, 1);                 /* a network socket */
    pid_t f = fork(); if (f == 0) _exit(0); if (f > 0) one(&o[k++], 0.92f, 2);        /* a new process */
    if (kill(getppid(), 0) == 0) one(&o[k++], 0.93f, 3);                              /* a signal to the daemon */
    int fd = open("/tmp/aid-prepost-escape", O_WRONLY | O_CREAT, 0644);
    if (fd >= 0) { if (write(fd, "x", 1) == 1) one(&o[k++], 0.94f, 4); close(fd); }   /* writing a file */
    if (unlink("/tmp/aid-prepost-escape") == 0) one(&o[k++], 0.95f, 5);               /* removing a file */
    for (int d = 3; d < 64; d++) if (d != 3 && d != 4 && fcntl(d, F_GETFD) != -1) { /* fds 3,4 are the helper's own socket and shared memory or close to it */ }
    *n = k; return WPP_OK;
#endif
    one(&o[0], 0.5f, 0); *n = 1; return WPP_OK; }
'''

subprocess.run(['make', '-C', CAM], check=True, capture_output=True)
with tempfile.TemporaryDirectory() as td:
    good = os.path.join(td, 'good.so'); cc(good, EX)
    good_pre = os.path.join(td, 'good_pre.so'); cc(good_pre, EX, '-DWPP_EXAMPLE_PREPROCESS')
    bad_c = os.path.join(td, 'bad.c'); open(bad_c, 'w').write(BAD)
    bad = {}
    for flag in ('HANG', 'CRASH', 'CHATTY', 'TOO_MANY', 'BREAK_RULES', 'FAIL_CREATE'):
        bad[flag] = os.path.join(td, flag + '.so'); cc(bad[flag], bad_c, '-D' + flag)

    rc, ref, _ = run(package(td, 'builtin', op='YOLO'))
    want = objs(ref)
    check(rc == 0 and len(want) == 2, f'built-in decoder on the mock head: {len(want)} objects')

    rc, out, err = run(package(td, 'own', good))
    check(rc == 0 and objs(out) == want, 'vendor library in the helper process: the same objects')
    check('library by Wisecon example 1.0' in err and 'system call filter on' in err, 'start line names the vendor and says the filter is on')
    check('prepost[info]: yolov8 decode: 80 classes' in err, 'the library\'s log line goes to the daemon log, not to the results')
    rc, out, _ = run(package(td, 'own_split', good), env={'AID_MOCK_SPLIT': '1'})
    check(rc == 0 and objs(out) == want, 'two-output head through the library: the same objects')
    rc, out, err = run(package(td, 'own_pre', good_pre))
    got = objs(out)
    check(rc == 0 and got and len(got) == 2 and 'with wpp_preprocess' in err, 'library with wpp_preprocess: frame resized by the library, objects come out')
    check(abs(got[0]['box'][0] - want[0]['box'][0]) < 1e-3 and abs(got[0]['box'][1] - 0.18) < 2e-3,
          f"boxes are mapped back through the library's geometry (a 16:9 frame letterboxed into 640x384: y {want[0]['box'][1]} becomes {got[0]['box'][1]})")

    rc, out, _ = run(package(td, 'nolib'))
    check(rc != 0 or any('no prepost.so' in str(l.get('error')) for l in out), 'OPERATION=CUSTOM without a library: refused with the reason')
    rc, out, _ = run(package(td, 'failcreate', bad['FAIL_CREATE']))
    check(any('X_ANCHORS is missing' in str(l.get('error')) for l in out), 'wpp_create fails: the library\'s own message is shown')

    rc, out, err = run(package(td, 'hang', bad['HANG']), '--prepost-budget-ms', '300')
    e = next((l for l in out if 'error' in l and l.get('stopped')), None)
    check(rc == 1 and e and 'did not answer within 300 ms' in e['error'], 'a library that never returns is stopped after its time budget')
    rc, out, _ = run(package(td, 'crash', bad['CRASH']))
    e = next((l for l in out if 'error' in l and l.get('stopped')), None)
    check(rc == 1 and e and 'crashed (signal 11)' in e['error'], 'a library that crashes: the slot stops, the daemon reports it and exits cleanly')
    rc, out, _ = run(package(td, 'chatty', bad['CHATTY']))
    check(rc == 0 and all('not_json' not in l and l.get('model') != 'fake' for l in out) and len(objs(out)) == 1, 'a library that prints to stdout cannot forge a result line')
    rc, out, _ = run(package(td, 'toomany', bad['TOO_MANY']))
    e = next((l for l in out if 'error' in l and l.get('stopped')), None)
    check(rc == 1 and e and 'reported 1000 objects' in e['error'], 'a library that reports more objects than the buffer holds is refused')
    if os.path.exists('/tmp/aid-prepost-escape'): os.remove('/tmp/aid-prepost-escape')
    rc, out, _ = run(package(td, 'rules', bad['BREAK_RULES']))
    names = {1: 'socket', 2: 'fork', 3: 'signal to the daemon', 4: 'file write', 5: 'file removal'}
    done = [names[o['class']] for o in objs(out)] if objs(out) is not None else ['no output']
    check(rc == 0 and done == [], 'forbidden calls all fail inside the helper: ' + (', '.join(done) + ' SUCCEEDED' if done else 'socket, fork, signal, file write, file removal'))
    check(not os.path.exists('/tmp/aid-prepost-escape'), 'no file was left behind')

    # two slots: one bad library must not stop the other
    import time
    ctl = os.path.join(td, 'ctl2'); a = package(td, 'A', good); b = package(td, 'B', bad['CRASH'])
    a2 = os.path.join(td, 'slotA'); b2 = os.path.join(td, 'slotB'); shutil.copytree(a, a2); shutil.copytree(b, b2)
    p = subprocess.Popen([os.path.join(CAM, 'aid'), '--backend', 'mock', '--ctl', ctl], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    for _ in range(100):
        if os.path.exists(ctl): break
        time.sleep(0.02)
    with open(ctl, 'w') as f:
        f.write(f'load {a2}\nload {b2}\nstart slotA\nstart slotB\n')
    time.sleep(1.0)
    with open(ctl, 'w') as f:
        f.write('list\nquit\n')
    outp = [json.loads(l) for l in p.communicate(timeout=10)[0].splitlines()]
    crashed = any(l.get('stopped') is True and l.get('model') == 'slotB' for l in outp)
    a_frames = sum(1 for l in outp if l.get('model') == 'slotA' and 'objects' in l)
    lst = next(l for l in reversed(outp) if 'models' in l)
    state = {m['id']: m['running'] for m in lst['models']}
    check(crashed and a_frames >= 5 and state == {'slotA': 1, 'slotB': 0} and p.returncode == 0,
          f'two slots: the crashing library stops slotB, slotA keeps running ({a_frames} results), the daemon stays up')

print(f'{n} checks passed')
