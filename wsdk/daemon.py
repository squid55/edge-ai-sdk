"""Camera-side AI daemon (prototype, runs on a PC).

One process, three jobs, like FwEyenixAi + FwAiRelay in one:
  capture   : frames from an image folder (loop), a video file, or an RTSP URL
  inference : every installed+started model runs on the latest frame at its own FPS;
              models are loaded/unloaded at run time, several at once, no restart
  outputs   : /events (SSE JSON metadata), /stream.mjpg (overlay), /snapshot.jpg,
              /api/* (install, start, stop, remove, list), / (admin page)

    python -m wsdk.daemon --source ../novatek-npu/data/eval --port 8080
"""
import argparse, re, sys
import collections
import glob
import io
import json
import os
import secrets
import platform
import queue
import shutil
import threading
import time
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import cv2
import numpy as np

from . import pkg, discover, __version__
from .backends import open_backend
from .postproc import open_processing

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, 'web')


class Source(threading.Thread):
    """Keeps the newest frame. Images loop at --fps; video/RTSP at their own pace."""

    def __init__(self, src, fps=10.0):
        super().__init__(daemon=True)
        self.src, self.fps = src, fps
        self.lock = threading.Lock()
        self.frame = None; self.seq = 0; self.ts = 0.0
        self.running = True

    def _images(self):
        files = sorted(glob.glob(os.path.join(self.src, '*.jpg')) + glob.glob(os.path.join(self.src, '*.png')))
        if not files:
            raise SystemExit(f'no images in {self.src}')
        while self.running:
            for f in files:
                img = cv2.imread(f)
                if img is not None:
                    self._put(img)
                time.sleep(1 / self.fps)

    def _video(self):
        while self.running:
            cap = cv2.VideoCapture(self.src)
            if not cap.isOpened():
                print('source open failed, retry in 3 s'); time.sleep(3); continue
            while self.running:
                ok, img = cap.read()
                if not ok:
                    break
                self._put(img)
                if not self.src.startswith('rtsp'):
                    time.sleep(1 / max(cap.get(cv2.CAP_PROP_FPS) or self.fps, 1))
            cap.release()
            if not self.src.startswith('rtsp'):
                continue  # loop file

    def _put(self, img):
        with self.lock:
            self.frame, self.seq, self.ts = img, self.seq + 1, time.time()

    def run(self):
        (self._images if os.path.isdir(self.src) else self._video)()

    def get(self):
        with self.lock:
            return self.frame, self.seq, self.ts


class Model:
    def __init__(self, loaded: pkg.Loaded, license_key=None):
        self.pkg = loaded; self.license_key = license_key     # the key opens a protected model
        self.id = loaded.id; self.name = loaded.name
        self.fps = pkg.cfg_get(loaded.cfg, 'FPS', 10.0, float)
        self.backend = None; self.pre = None; self.decode = None; self.close_processing = None
        self.state = 'installed'
        self.last_seq = -1; self.last_t = 0.0
        self.objects = []; self.raw_count = 0; self.stats = {'frames': 0, 'infer_ms': 0.0, 'post_ms': 0.0}
        self.error = ''
        self.settings_path = os.path.join(loaded.dir, 'settings.json')
        self.settings = {'classes': None, 'zones': [], 'test': False, 'min_score': None}
        if os.path.exists(self.settings_path):
            try:
                self.settings.update(json.load(open(self.settings_path)))
            except Exception:  # noqa
                pass

    def update_settings(self, new):
        """classes: list of enabled labels or null (= all); zones: [{name, points:[[x,y]..] 0..1}]; test: overlay only;
        min_score: override the package threshold upwards (never below it)."""
        if 'classes' in new:
            c = new['classes']
            self.settings['classes'] = None if c is None else [x for x in c if x in self.pkg.labels]
        if 'zones' in new:
            zs = []
            for z in new['zones'] or []:
                pts = [[min(max(float(x), 0), 1), min(max(float(y), 0), 1)] for x, y in z.get('points', [])]
                if len(pts) >= 3:
                    zs.append({'name': str(z.get('name', f'zone{len(zs) + 1}'))[:40], 'points': pts})
            self.settings['zones'] = zs
        if 'test' in new:
            self.settings['test'] = bool(new['test'])
        if 'min_score' in new:
            v = new['min_score']
            self.settings['min_score'] = None if v in (None, '') else min(max(float(v), 0), 1)
        json.dump(self.settings, open(self.settings_path, 'w'), ensure_ascii=False, indent=1)
        return self.settings

    def apply_filter(self, objs):
        st = self.settings; out = []
        for o in objs:
            if st['classes'] is not None and o['label'] not in st['classes']:
                continue
            if st['min_score'] is not None and o['score'] < st['min_score']:
                continue
            if st['zones']:
                cx = (o['box'][0] + o['box'][2]) / 2; cy = (o['box'][1] + o['box'][3]) / 2
                hit = None
                for z in st['zones']:
                    poly = np.array(z['points'], np.float32)
                    if cv2.pointPolygonTest(poly, (cx, cy), False) >= 0:
                        hit = z['name']; break
                if hit is None:
                    continue
                o = dict(o, zone=hit)
            out.append(o)
        return out

    def start(self):
        kind = self.pkg.manifest.get('backend', 'onnx')
        self.backend = open_backend(kind, self.pkg.model_source(self.license_key), self.pkg.cfg)
        try:
            self.pre, self.decode, self.close_processing = open_processing(self.pkg, self.pkg.manifest.get('target', 'pc'))
        except Exception:
            self.backend.close(); self.backend = None
            raise
        self.state = 'running'; self.error = ''

    def stop(self):
        if self.backend:
            self.backend.close()
        if self.close_processing:
            self.close_processing()
        self.close_processing = None
        self.backend = None; self.state = 'installed'; self.objects = []

    def step(self, frame, seq):
        if self.state != 'running' or self.backend is None or seq == self.last_seq:
            return None
        now = time.time()
        if now - self.last_t < 1 / self.fps:
            return None
        self.last_seq, self.last_t = seq, now
        t0 = time.perf_counter()
        x, geom, size = self.pre(frame)
        outs = self.backend.infer(x)
        t1 = time.perf_counter()
        raw = self.decode(outs, self.pkg.cfg, self.pkg.labels, geom, size)
        objs = self.apply_filter(raw)
        t2 = time.perf_counter()
        self.objects = objs; self.raw_count = len(raw)
        s = self.stats; s['frames'] += 1
        s['infer_ms'] = round(0.9 * s['infer_ms'] + 0.1 * (t1 - t0) * 1e3, 1) if s['frames'] > 1 else round((t1 - t0) * 1e3, 1)
        s['post_ms'] = round(0.9 * s['post_ms'] + 0.1 * (t2 - t1) * 1e3, 2)
        ev = {'model': self.id, 'name': self.name, 'seq': seq, 'ts': round(now, 3),
              'infer_ms': round((t1 - t0) * 1e3, 1), 'objects': objs, 'raw': len(raw)}
        if self.settings['test']:
            ev['test'] = True
        return ev

    def info(self):
        return {'id': self.id, 'name': self.name, 'state': self.state, 'fps': self.fps,
                'input': self.pkg.manifest['input'], 'backend': self.pkg.manifest.get('backend'),
                'operation': self.pkg.cfg['OPERATION'], 'classes': self.pkg.labels, 'stats': self.stats,
                'error': self.error, 'target': self.pkg.manifest.get('target'),
                'compile': self.pkg.manifest.get('compile'), 'signature': self.pkg.manifest.get('signature'),
                'customer': self.pkg.manifest.get('customer'), 'created': self.pkg.manifest.get('created'),
                'settings': self.settings, 'raw_count': self.raw_count,
                'has_prev': ENGINE is not None and ENGINE._prev_dir(self.pkg.manifest.get('index', 0)) is not None,
                'installed_at': time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(os.path.getmtime(self.pkg.dir)))}


class Engine(threading.Thread):
    def __init__(self, source: Source, install_dir, license_key=None, backend='onnx', target='pc', allow_unsigned_code=False):
        super().__init__(daemon=True)
        self.allow_unsigned_code = allow_unsigned_code
        self.source, self.install_dir = source, install_dir
        self.license_key, self.backend_kind, self.target = license_key, backend, target
        self.models = {}; self.lock = threading.Lock()
        self.subscribers = set()
        self.frames = {}   # seq -> frame, recent only, so overlays use the frame a result came from
        self.started = time.time()
        self.events = collections.deque(maxlen=200)   # recent metadata, for diagnostics
        self.errors = collections.deque(maxlen=100)   # (ts, where, message)
        self.report_url = None
        self.store = collections.deque(maxlen=300)    # detections with thumbnails, for the Events tab
        self.thumbs = {}                              # event id -> jpeg bytes
        self._last_thumb = {}                         # model id -> ts, at most one stored event per model per second
        os.makedirs(install_dir, exist_ok=True)
        for d in sorted(glob.glob(os.path.join(install_dir, '*'))):
            if d.endswith('.prev') or d.startswith(os.path.join(install_dir, '_')):
                continue   # kept previous versions and the upload folder are not models
            if os.path.isfile(os.path.join(d, 'manifest.json')):
                m = Model(pkg.Loaded(d), self.license_key); self.models[m.id] = m
        self.last_frame = None
        self.setup_path = os.path.join(install_dir, 'setup.json')

    def setup(self):
        try:
            return json.load(open(self.setup_path))
        except Exception:  # noqa
            return {'done': False}

    def set_setup(self, data):
        cur = self.setup(); cur.update({k: data[k] for k in ('done', 'model', 'time_to_first_detection_s', 'lang') if k in data})
        cur['ts'] = time.strftime('%Y-%m-%dT%H:%M:%S'); json.dump(cur, open(self.setup_path, 'w')); return cur

    def log_error(self, where, msg):
        self.errors.append({'ts': round(time.time(), 3), 'where': where, 'message': str(msg)})
        print(f'[aid] ERROR {where}: {msg}')

    # ---- management (called from HTTP threads)
    def _slot_of(self, index):
        for m in self.models.values():
            if int(m.pkg.manifest.get('index', -1)) == int(index):
                return m
        return None

    def _prev_dir(self, index):
        d = os.path.join(self.install_dir, '_prev', f'{int(index):03d}')
        subs = os.listdir(d) if os.path.isdir(d) else []
        return os.path.join(d, subs[0]) if subs else None

    def install(self, wpk_path):
        """Verify + load-check, then put the package in its slot (index). Whatever was in that slot, any name or
        version, is kept under _prev/<index>/ for rollback. A running slot keeps running on the new package."""
        stem = os.path.splitext(os.path.basename(wpk_path))[0]
        man = pkg.verify(wpk_path, self.license_key, self.backend_kind, self.target); pkg.check_name(wpk_path, man)
        if man.get('protect') and not self.license_key:
            raise ValueError(f"the model in this package is locked to the licence of {man['protect'].get('key_id')}. Start with --license-key")
        code = [fn for fn in ('prepost.so', 'prepost.pc.so', 'postproc.py') if fn in man.get('files', {})]
        if code and not self.license_key and not self.allow_unsigned_code:      # nobody vouched for it: do not run it
            raise ValueError(f"this package holds program code ({', '.join(code)}) and this simulator does not check signatures. "
                             'On your own PC start it with --allow-unsigned-code; anywhere else start it with --license-key and sign the package')
        index = int(man.get('index', 0))
        pd = os.path.join(self.install_dir, '_prev', f'{index:03d}')
        with self.lock:
            old = self._slot_of(index)
            was_running = bool(old and old.state == 'running')
            if old:
                old.stop()
                shutil.rmtree(pd, ignore_errors=True); os.makedirs(pd)
                os.rename(old.pkg.dir, os.path.join(pd, old.id))
                self.models.pop(old.id, None)
        def restore(err):
            if old:
                shutil.rmtree(os.path.join(self.install_dir, stem), ignore_errors=True)
                os.rename(os.path.join(pd, old.id), old.pkg.dir); shutil.rmtree(pd, ignore_errors=True)
                with self.lock:
                    self.models[old.id] = old
                if was_running:
                    try:
                        old.start()
                    except Exception as e:  # noqa
                        self.log_error('install/restore', e)
            self.log_error('install', err)
        try:
            d, _ = pkg.extract(wpk_path, self.install_dir, self.license_key, self.backend_kind, self.target)
            m = Model(pkg.Loaded(d), self.license_key)
            m.start()            # load check: a package the runtime cannot open is refused here, not at Start
            if not was_running:
                m.stop()
            open(os.path.join(d, 'desired.json'), 'w').write(json.dumps({'run': was_running}))
        except Exception as e:  # noqa
            restore(e)
            raise ValueError('install refused: ' + str(e)[:200])
        with self.lock:
            self.models[m.id] = m
        return m.info()

    def rollback(self, mid):
        with self.lock:
            m = self.models[mid]
        index = int(m.pkg.manifest.get('index', 0))
        prev = self._prev_dir(index)
        if not prev:
            raise ValueError('no previous version for this slot')
        with self.lock:
            running = m.state == 'running'; m.stop()
            shutil.rmtree(m.pkg.dir, ignore_errors=True); self.models.pop(mid, None)
            dst = os.path.join(self.install_dir, os.path.basename(prev)); os.rename(prev, dst)
            shutil.rmtree(os.path.dirname(prev), ignore_errors=True)
            m = Model(pkg.Loaded(dst), self.license_key); self.models[m.id] = m
        if running:
            self.set_state(m.id, True)
        return m.info()

    def health(self):
        frame, seq, ts = self.source.get()
        with self.lock:
            models = [m.info() for m in self.models.values()]
        return {'version': __version__, 'backend': self.backend_kind, 'target': self.target,
                'uptime_s': round(time.time() - self.started), 'host': platform.node(),
                'time': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'clock_ok': time.time() > 1.7e9, 'service_url': self.report_url,
                'running': sum(1 for m in models if m['state'] == 'running'), 'setup_done': self.setup().get('done', False),
                'source': {'kind': self.source.src, 'seq': seq, 'frame_age_s': round(time.time() - ts, 2) if ts else None},
                'models': [{k: m[k] for k in ('id', 'state', 'stats', 'error')} for m in models],
                'errors': len(self.errors), 'ok': all(m['state'] != 'error' for m in models) and frame is not None,
                'sd': SD.status() if SD else None}

    def diag(self):
        return {'health': self.health(), 'errors': list(self.errors), 'recent_events': list(self.events)[-50:],
                'models': self.list(), 'config': {'install_dir': self.install_dir, 'license_key_set': bool(self.license_key),
                                                  'report_url': self.report_url}}

    def set_state(self, mid, run):
        with self.lock:
            m = self.models[mid]
            try:
                (m.start if run else m.stop)()
                open(os.path.join(m.pkg.dir, 'desired.json'), 'w').write(json.dumps({'run': bool(run)}))
            except Exception as e:  # noqa
                m.state = 'error'; m.error = str(e); self.log_error(f'{"start" if run else "stop"} {mid}', e); raise
            return m.info()

    def remove(self, mid):
        with self.lock:
            m = self.models.pop(mid)
            m.stop(); shutil.rmtree(m.pkg.dir, ignore_errors=True)

    def list(self):
        with self.lock:
            return [m.info() for m in self.models.values()]

    # ---- inference loop
    def run(self):
        while True:
            frame, seq, ts = self.source.get()
            if frame is None:
                time.sleep(0.05); continue
            with self.lock:
                models = [m for m in self.models.values() if m.state == 'running']
                if seq not in self.frames:
                    self.frames[seq] = frame
                    for old in [s for s in self.frames if s < seq - 16]:
                        del self.frames[old]
            did = False
            for m in models:
                try:
                    ev = m.step(frame, seq)
                except Exception as e:  # noqa
                    if m.state != 'running':  # stopped or removed mid-step: not an error
                        continue
                    m.state = 'error'; m.error = str(e); self.log_error(f'model {m.id}', e); continue
                if ev:
                    did = True; self.publish(ev)
                    if ev['objects'] and now_ok(self._last_thumb, m.id, 1.0):
                        self.store_event(ev, frame)
            if not did:
                time.sleep(0.005)

    # ---- event store (thumbnails for the Events tab)
    def store_event(self, ev, frame):
        img = frame.copy(); h, w = img.shape[:2]
        for o in ev['objects']:
            x1, y1, x2, y2 = (int(o['box'][0] * w), int(o['box'][1] * h), int(o['box'][2] * w), int(o['box'][3] * h))
            cv2.rectangle(img, (x1, y1), (x2, y2), (0, 140, 255), max(2, w // 400))
        scale = 320 / w
        th = cv2.resize(img, (320, int(h * scale)))
        ok, jpg = cv2.imencode('.jpg', th, [cv2.IMWRITE_JPEG_QUALITY, 70])
        eid = secrets.token_hex(4)
        rec = {'id': eid, 'ts': ev['ts'], 'model': ev['model'], 'name': ev['name'],
               'labels': sorted({o['label'] for o in ev['objects']}), 'count': len(ev['objects']),
               'zones': sorted({o['zone'] for o in ev['objects'] if o.get('zone')}),
               'test': bool(ev.get('test')), 'alarm': bool(ev.get('alarm')), 'objects': ev['objects']}
        with self.lock:
            if len(self.store) == self.store.maxlen:
                self.thumbs.pop(self.store[0]['id'], None)
            self.store.append(rec); self.thumbs[eid] = jpg.tobytes()
        return rec

    def list_events(self, model=None, label=None, limit=60, include_test=True):
        with self.lock:
            items = list(self.store)
        out = []
        for r in reversed(items):
            if model and r['model'] != model:
                continue
            if label and label not in r['labels']:
                continue
            if not include_test and r['test']:
                continue
            out.append({k: v for k, v in r.items() if k != 'objects'})
            if len(out) >= limit:
                break
        return out

    def test_alarm(self, mid):
        """Fire a synthetic detection through every output, like Axis 'Test alarm': the user checks the
        integration chain (SSE consumers, relay, VMS) without walking in front of the camera."""
        with self.lock:
            m = self.models[mid]
        frame, seq, ts = self.source.get()
        ev = {'model': m.id, 'name': m.name, 'seq': seq, 'ts': round(time.time(), 3), 'infer_ms': 0.0,
              'objects': [{'label': m.pkg.labels[0] if m.pkg.labels else 'test', 'score': 1.0, 'box': [0.35, 0.3, 0.65, 0.8]}],
              'raw': 1, 'test': True, 'alarm': True}
        self.publish(ev)
        rec = self.store_event(ev, frame) if frame is not None else None
        return {'ok': True, 'event': rec, 'subscribers': len(self.subscribers)}

    def report_zip(self):
        """One file to send to support: diagnostics, settings, snapshot, recent events (Axis server report)."""
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('diag.json', json.dumps(self.diag(), ensure_ascii=False, indent=1))
            z.writestr('events.json', json.dumps(self.list_events(limit=300), ensure_ascii=False, indent=1))
            img = self.overlay()
            if img is not None:
                ok, jpg = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 80]); z.writestr('snapshot.jpg', jpg.tobytes())
            for m in self.list():
                z.writestr(f"models/{m['id']}/settings.json", json.dumps(m['settings'], ensure_ascii=False, indent=1))
        return buf.getvalue()

    # ---- subscribers (SSE)
    def publish(self, ev):
        self.events.append(ev)
        data = json.dumps(ev, ensure_ascii=False)
        for q in list(self.subscribers):
            try:
                q.put_nowait(data)
            except queue.Full:
                pass

    def overlay(self, scores=True, zones=True, names=True):
        with self.lock:
            models = [m for m in self.models.values() if m.state == 'running']
            done = [m.last_seq for m in models if m.last_seq >= 0]
            target = max(done) if done else -1
            frame = self.frames.get(target)
        if frame is None:
            frame, seq, ts = self.source.get()
            if frame is None:
                return None
        img = frame.copy(); h, w = img.shape[:2]
        # Okabe-Ito, colour-blind safe (BGR): blue, orange, green, vermilion
        palette = [(178, 114, 0), (0, 159, 230), (115, 158, 0), (0, 94, 213)]
        # zones for every running model; boxes only if they were computed on this frame or one just before it
        for i, m in enumerate(models):
            col = palette[i % 4]
            fresh = m.last_seq >= target - 1
            if zones:
                for z in m.settings['zones']:
                    pts = np.array([[int(x * w), int(y * h)] for x, y in z['points']], np.int32)
                    ov = img.copy(); cv2.fillPoly(ov, [pts], col); cv2.addWeighted(ov, 0.12, img, 0.88, 0, img)
                    cv2.polylines(img, [pts], True, col, 2)
                    cv2.putText(img, z['name'], (pts[0][0] + 4, pts[0][1] + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, col, 1)
            for o in (m.objects if fresh else []):
                x1, y1, x2, y2 = (int(o['box'][0] * w), int(o['box'][1] * h), int(o['box'][2] * w), int(o['box'][3] * h))
                cv2.rectangle(img, (x1, y1), (x2, y2), col, 2)
                txt = f"{o['label']} {o['score']:.2f}" if scores else o['label']
                (tw, th), _ = cv2.getTextSize(txt, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
                cv2.rectangle(img, (x1, max(y1 - th - 8, 0)), (x1 + tw + 6, max(y1, th + 8)), col, -1)
                cv2.putText(img, txt, (x1 + 3, max(y1 - 4, th + 2)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
            if names:
                tag = f"{m.name}" + (" TEST" if m.settings['test'] else "") + (f" {m.stats['infer_ms']} ms" if scores else "")
                cv2.putText(img, tag, (8, 20 + 20 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.55, col, 2)
        return img


def now_ok(table, key, min_gap):
    t = time.time()
    if t - table.get(key, 0) < min_gap:
        return False
    table[key] = t; return True


class SdWatcher(threading.Thread):
    """Unattended install from a memory card: every .wpk in the card root is installed once (name+size+mtime remembered),
    started, and answered with <name>.result.txt next to it plus one line in wisecon-results.log. No network needed."""

    def __init__(self, engine, sd_dir, period=2.0):
        super().__init__(daemon=True)
        self.engine, self.dir, self.period = engine, sd_dir, period
        self.seen_path = os.path.join(engine.install_dir, 'sd_seen.json')
        try:
            self.seen = json.load(open(self.seen_path))
        except Exception:  # noqa
            self.seen = {}
        self.last = None      # {'file','ok','msg','time'} for /api/health and the admin page

    def run(self):
        while True:
            try:
                self.scan()
            except Exception as e:  # noqa
                self.engine.log_error('sd', e)
            time.sleep(self.period)

    def scan(self):
        if not os.path.isdir(self.dir):
            return
        files = sorted(glob.glob(os.path.join(self.dir, '*.wpk')))
        # several versions of one slot on the card: only the highest is installed (by number, so 10 is above 2)
        newest = {}
        for f in files:
            m = re.fullmatch(r'(\d{3})_[A-Za-z0-9]+_(\d+)_\d+x\d+\.wpk', os.path.basename(f))
            if m and int(m.group(2)) >= newest.get(m.group(1), (0, None))[0]:
                newest[m.group(1)] = (int(m.group(2)), f)
        for f in files:
            st = os.stat(f); key = f'{os.path.basename(f)}:{st.st_size}:{int(st.st_mtime)}'
            if key in self.seen:
                continue
            if time.time() - st.st_mtime < 3:      # still being copied
                continue
            m = re.fullmatch(r'(\d{3})_[A-Za-z0-9]+_(\d+)_\d+x\d+\.wpk', os.path.basename(f))
            skip = m and newest[m.group(1)][1] != f and os.path.basename(newest[m.group(1)][1])
            self.handle(f, key, skip)

    def handle(self, f, key, newer=None):
        name = os.path.basename(f)
        try:
            if newer:
                raise ValueError(f'not installed: {newer} on this card is a newer version for the same slot')
            if not re.fullmatch(r'\d{3}_[A-Za-z0-9]+_\d+_\d+x\d+\.wpk', name):
                raise ValueError('file name must be NNN_Name_V_WxH.wpk')
            info = self.engine.install(f)
            self.engine.set_state(info['id'], True)
            ok, msg = True, f"installed and running as {info['id']}"
        except Exception as e:  # noqa
            ok, msg = False, str(e)[:300]
        self.seen[key] = {'ok': ok, 'time': time.strftime('%Y-%m-%dT%H:%M:%S')}
        json.dump(self.seen, open(self.seen_path, 'w'))
        self.last = {'file': name, 'ok': ok, 'msg': msg, 'time': self.seen[key]['time']}
        line = f"{self.last['time']} {'OK  ' if ok else 'FAIL'} {name}: {msg}"
        print('[aid] sd', line, flush=True)
        try:
            open(os.path.join(self.dir, name[:-4] + '.result.txt'), 'w').write(
                ('OK\n' if ok else 'FAIL\n') + msg + '\n' + self.last['time'] + '\n')
            open(os.path.join(self.dir, 'wisecon-results.log'), 'a').write(line + '\n')
        except OSError as e:
            self.engine.log_error('sd write', e)   # read-only card: the admin page still shows the result

    def status(self):
        return {'dir': self.dir, 'present': os.path.isdir(self.dir), 'last': self.last}


ENGINE: Engine = None
SD: SdWatcher = None
UPLOAD_DIR = None
FEEDBACK_DIR = None


def save_feedback(comment, category='other', contact='', attach=None, seq=None, model=None):
    """Bundle: comment + what the user agreed to attach (diag, snapshot, recent events).
    Kept on the device; forwarded to the service if --report-url is set. seq = single ease question 1..7."""
    attach = attach or {'diag': True, 'snapshot': True, 'events': True}
    ts = time.strftime('%Y%m%d-%H%M%S')
    d = os.path.join(FEEDBACK_DIR, ts); os.makedirs(d, exist_ok=True)
    bundle = {'ts': ts, 'category': category, 'comment': comment, 'contact': contact, 'model': model,
              'seq': seq, 'attached': [k for k, v in attach.items() if v], 'version': __version__}
    if attach.get('diag'):
        bundle['diag'] = ENGINE.diag()
    else:
        bundle['diag'] = {'health': {'version': __version__, 'host': platform.node()}}
    if attach.get('events'):
        bundle['events'] = ENGINE.list_events(limit=50)
    json.dump(bundle, open(os.path.join(d, 'feedback.json'), 'w'), ensure_ascii=False, indent=1)
    if attach.get('snapshot'):
        img = ENGINE.overlay()
        if img is not None:
            cv2.imwrite(os.path.join(d, 'snapshot.jpg'), img)
    result = {'id': ts, 'saved': d, 'forwarded': False}
    if ENGINE.report_url:
        try:
            body = json.dumps(bundle, ensure_ascii=False).encode()
            req = urllib.request.Request(ENGINE.report_url.rstrip('/') + '/feedback', body, {'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=5) as r:
                result['forwarded'] = r.status == 200
        except Exception as e:  # noqa
            result['forward_error'] = str(e); ENGINE.log_error('feedback/forward', e)
    return result


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *a):
        if '/stream' not in self.path and '/events' not in self.path:
            print('[aid]', fmt % a)

    def _json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code); self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path); p = u.path
        if p == '/':
            b = open(os.path.join(WEB, 'index.html'), 'rb').read()
            self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(b))); self.end_headers(); return self.wfile.write(b)
        if p in ('/pico.min.css', '/wisecam.css', '/logo.jpg'):
            b = open(os.path.join(WEB, p[1:]), 'rb').read()
            self.send_response(200); self.send_header('Content-Type', 'image/jpeg' if p.endswith('.jpg') else 'text/css'); self.send_header('Cache-Control', 'max-age=86400' if p == '/pico.min.css' else 'no-cache')
            self.send_header('Content-Length', str(len(b))); self.end_headers(); return self.wfile.write(b)
        if p == '/api/models':
            return self._json(ENGINE.list())
        if p == '/api/setup':
            return self._json(ENGINE.setup())
        if p == '/api/events':
            qs = parse_qs(u.query)
            return self._json(ENGINE.list_events(qs.get('model', [None])[0], qs.get('label', [None])[0],
                                                 int(qs.get('limit', ['60'])[0]), qs.get('test', ['1'])[0] != '0'))
        if p.startswith('/api/events/') and p.endswith('.jpg'):
            b = ENGINE.thumbs.get(p[len('/api/events/'):-4])
            if not b:
                return self._json({'error': 'no such event'}, 404)
            self.send_response(200); self.send_header('Content-Type', 'image/jpeg')
            self.send_header('Content-Length', str(len(b))); self.end_headers(); return self.wfile.write(b)
        if p == '/api/report.zip':
            b = ENGINE.report_zip()
            self.send_response(200); self.send_header('Content-Type', 'application/zip')
            self.send_header('Content-Disposition', f'attachment; filename="aid-report-{platform.node()}-{time.strftime("%Y%m%d-%H%M%S")}.zip"')
            self.send_header('Content-Length', str(len(b))); self.end_headers(); return self.wfile.write(b)
        if p == '/api/health':
            return self._json(ENGINE.health())
        if p == '/api/diag':
            return self._json(ENGINE.diag())
        if p == '/api/feedback':
            return self._json(sorted(os.listdir(FEEDBACK_DIR)))
        qs = parse_qs(u.query)
        ov = dict(scores=qs.get('scores', ['1'])[0] != '0', zones=qs.get('zones', ['1'])[0] != '0', names=qs.get('names', ['1'])[0] != '0')
        if p == '/snapshot.jpg':
            img = ENGINE.overlay(**ov)
            if img is None:
                return self._json({'error': 'no frame'}, 503)
            ok, jpg = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 80]); b = jpg.tobytes()
            self.send_response(200); self.send_header('Content-Type', 'image/jpeg')
            self.send_header('Content-Length', str(len(b))); self.end_headers(); return self.wfile.write(b)
        if p == '/stream.mjpg':
            self.send_response(200); self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=frame')
            self.send_header('Cache-Control', 'no-cache'); self.end_headers()
            try:
                while True:
                    img = ENGINE.overlay(**ov)
                    if img is not None:
                        ok, jpg = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 75]); b = jpg.tobytes()
                        self.wfile.write(b'--frame\r\nContent-Type: image/jpeg\r\nContent-Length: ' + str(len(b)).encode() + b'\r\n\r\n' + b + b'\r\n')
                    time.sleep(0.1)
            except (BrokenPipeError, ConnectionResetError):
                return
        if p == '/events':
            q = queue.Queue(maxsize=100); ENGINE.subscribers.add(q)
            self.send_response(200); self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-cache'); self.end_headers()
            try:
                while True:
                    try:
                        data = q.get(timeout=15)
                        self.wfile.write(f'data: {data}\n\n'.encode())
                    except queue.Empty:
                        self.wfile.write(b': keepalive\n\n')
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                ENGINE.subscribers.discard(q)
            return
        self._json({'error': 'not found'}, 404)

    def do_POST(self):
        u = urlparse(self.path); p = u.path; qs = parse_qs(u.query)
        n = int(self.headers.get('Content-Length', 0)); body = self.rfile.read(n) if n else b''
        try:
            if p == '/api/upload':
                name = os.path.basename(qs.get('name', ['upload.wpk'])[0])
                if not pkg.NAME_RE.match(name):
                    return self._json({'error': 'file name must be NNN_Name_V_WxH.wpk'}, 400)
                dst = os.path.join(UPLOAD_DIR, name); open(dst, 'wb').write(body)
                return self._json(ENGINE.install(dst))
            if p == '/api/setup':
                return self._json(ENGINE.set_setup(json.loads(body or b'{}')))
            if p == '/api/feedback':
                fb = json.loads(body or b'{}')
                if not fb.get('comment', '').strip():
                    return self._json({'error': 'comment required'}, 400)
                return self._json(save_feedback(fb['comment'][:4000], fb.get('category', 'other'), fb.get('contact', '')[:200],
                                                fb.get('attach'), fb.get('seq'), fb.get('model')))
            parts = p.strip('/').split('/')
            if len(parts) == 4 and parts[:2] == ['api', 'models']:
                mid, action = parts[2], parts[3]
                if action == 'start':
                    return self._json(ENGINE.set_state(mid, True))
                if action == 'stop':
                    return self._json(ENGINE.set_state(mid, False))
                if action == 'remove':
                    ENGINE.remove(mid); return self._json({'ok': True})
                if action == 'rollback':
                    return self._json(ENGINE.rollback(mid))
                if action == 'settings':
                    with ENGINE.lock:
                        m = ENGINE.models[mid]
                    m.update_settings(json.loads(body or b'{}')); return self._json(m.info())
                if action == 'test-alarm':
                    return self._json(ENGINE.test_alarm(mid))
            self._json({'error': 'not found'}, 404)
        except KeyError:
            self._json({'error': 'no such model'}, 404)
        except Exception as e:  # noqa
            self._json({'error': str(e)}, 400)


def main():
    global ENGINE, UPLOAD_DIR, FEEDBACK_DIR
    ap = argparse.ArgumentParser()
    ap.add_argument('--source', required=True, help='image folder | video file | rtsp://...')
    ap.add_argument('--fps', type=float, default=10, help='frame rate when looping images')
    ap.add_argument('--port', type=int, default=8080)
    ap.add_argument('--install-dir', default=os.path.join(os.path.dirname(HERE), 'installed') if os.path.isdir(os.path.join(os.path.dirname(HERE), 'tests')) and not getattr(sys, 'frozen', False) else os.path.expanduser('~/.wisecon/installed'))
    ap.add_argument('--autostart', action='store_true', help='at boot, start the models that were running before (desired.json)')
    ap.add_argument('--license-key', help='if set, only packages signed with this key install')
    ap.add_argument('--allow-unsigned-code', action='store_true', help='run the pre/post-processing library of an unsigned package. For your own PC only: anyone who can reach this port could then run code on it')
    ap.add_argument('--backend', default='onnx'); ap.add_argument('--target', default='pc')
    ap.add_argument('--report-url', help='compile service base URL; feedback bundles are forwarded there')
    ap.add_argument('--feedback-dir', default=None)
    ap.add_argument('--no-discovery', action='store_true', help='do not answer LAN discovery (UDP 18080)')
    ap.add_argument('--sd', help='memory-card folder to watch: every .wpk there is installed and started once, result written next to it')
    a = ap.parse_args()
    UPLOAD_DIR = os.path.join(a.install_dir, '_uploads'); os.makedirs(UPLOAD_DIR, exist_ok=True)
    src = Source(a.source, a.fps); src.start()
    FEEDBACK_DIR = a.feedback_dir or os.path.join(os.path.dirname(HERE), 'feedback'); os.makedirs(FEEDBACK_DIR, exist_ok=True)
    ENGINE = Engine(src, a.install_dir, a.license_key, a.backend, a.target, a.allow_unsigned_code); ENGINE.report_url = a.report_url
    if a.autostart:   # bring back what was running before the restart; a model the user stopped stays stopped
        for mid, m in list(ENGINE.models.items()):
            try:
                want = json.load(open(os.path.join(m.pkg.dir, 'desired.json'))).get('run', True)
            except Exception:  # noqa
                want = True   # legacy install without a record: start it, as before
            if not want:
                continue
            try:
                ENGINE.set_state(mid, True)
            except Exception as e:  # noqa
                print('autostart', mid, 'failed:', e)
    ENGINE.start()
    if not a.no_discovery:
        discover.respond(lambda: {'host': platform.node(), 'http_port': a.port, 'version': __version__, 'target': a.target, 'requires_signature': bool(a.license_key),
                                  'running': sum(1 for m in ENGINE.models.values() if m.state == 'running'), 'models': len(ENGINE.models)})
    if a.sd:
        global SD
        SD = SdWatcher(ENGINE, a.sd); SD.start()
    print(f'aid v{__version__}: admin http://localhost:{a.port}/  events /events  stream /stream.mjpg  models={list(ENGINE.models)}')
    ThreadingHTTPServer(('0.0.0.0', a.port), Handler).serve_forever()


if __name__ == '__main__':
    main()
