"""Camera-side AI daemon (prototype, runs on a PC).

One process, three jobs, like FwEyenixAi + FwAiRelay in one:
  capture   : frames from an image folder (loop), a video file, or an RTSP URL
  inference : every installed+started model runs on the latest frame at its own FPS;
              models are loaded/unloaded at run time, several at once, no restart
  outputs   : /events (SSE JSON metadata), /stream.mjpg (overlay), /snapshot.jpg,
              /api/* (install, start, stop, remove, list), / (admin page)

    python -m wsdk.daemon --source ../novatek-npu/data/eval --port 8080
"""
import argparse
import collections
import glob
import json
import os
import platform
import queue
import shutil
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import cv2
import numpy as np

from . import pkg, __version__
from .backends import open_backend
from .postproc import Pre, load_decoder

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(os.path.dirname(HERE), 'web')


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
    def __init__(self, loaded: pkg.Loaded):
        self.pkg = loaded
        self.id = loaded.id; self.name = loaded.name
        self.fps = pkg.cfg_get(loaded.cfg, 'FPS', 10.0, float)
        self.backend = None; self.pre = None; self.decode = None
        self.state = 'installed'
        self.last_seq = -1; self.last_t = 0.0
        self.objects = []; self.stats = {'frames': 0, 'infer_ms': 0.0, 'post_ms': 0.0}
        self.error = ''

    def start(self):
        kind = self.pkg.manifest.get('backend', 'onnx')
        self.backend = open_backend(kind, self.pkg.model_path, self.pkg.cfg)
        self.pre = Pre(self.pkg.cfg)
        self.decode = load_decoder(self.pkg.cfg, self.pkg.postproc_path)
        self.state = 'running'; self.error = ''

    def stop(self):
        if self.backend:
            self.backend.close()
        self.backend = None; self.state = 'installed'; self.objects = []

    def step(self, frame, seq):
        if self.state != 'running' or seq == self.last_seq:
            return None
        now = time.time()
        if now - self.last_t < 1 / self.fps:
            return None
        self.last_seq, self.last_t = seq, now
        t0 = time.perf_counter()
        x, geom, size = self.pre(frame)
        outs = self.backend.infer(x)
        t1 = time.perf_counter()
        objs = self.decode(outs, self.pkg.cfg, self.pkg.labels, geom, size)
        t2 = time.perf_counter()
        self.objects = objs
        s = self.stats; s['frames'] += 1
        s['infer_ms'] = round(0.9 * s['infer_ms'] + 0.1 * (t1 - t0) * 1e3, 1) if s['frames'] > 1 else round((t1 - t0) * 1e3, 1)
        s['post_ms'] = round(0.9 * s['post_ms'] + 0.1 * (t2 - t1) * 1e3, 2)
        return {'model': self.id, 'name': self.name, 'seq': seq, 'ts': round(now, 3),
                'infer_ms': round((t1 - t0) * 1e3, 1), 'objects': objs}

    def info(self):
        return {'id': self.id, 'name': self.name, 'state': self.state, 'fps': self.fps,
                'input': self.pkg.manifest['input'], 'backend': self.pkg.manifest.get('backend'),
                'operation': self.pkg.cfg['OPERATION'], 'classes': self.pkg.labels, 'stats': self.stats,
                'error': self.error, 'target': self.pkg.manifest.get('target'),
                'compile': self.pkg.manifest.get('compile'), 'signature': self.pkg.manifest.get('signature'),
                'customer': self.pkg.manifest.get('customer'), 'created': self.pkg.manifest.get('created')}


class Engine(threading.Thread):
    def __init__(self, source: Source, install_dir, license_key=None, backend='onnx', target='pc'):
        super().__init__(daemon=True)
        self.source, self.install_dir = source, install_dir
        self.license_key, self.backend_kind, self.target = license_key, backend, target
        self.models = {}; self.lock = threading.Lock()
        self.subscribers = set()
        self.frames = {}   # seq -> frame, recent only, so overlays use the frame a result came from
        self.started = time.time()
        self.events = collections.deque(maxlen=200)   # recent metadata, for diagnostics
        self.errors = collections.deque(maxlen=100)   # (ts, where, message)
        self.report_url = None
        os.makedirs(install_dir, exist_ok=True)
        for d in sorted(glob.glob(os.path.join(install_dir, '*'))):
            if os.path.isfile(os.path.join(d, 'manifest.json')):
                m = Model(pkg.Loaded(d)); self.models[m.id] = m
        self.last_frame = None

    def log_error(self, where, msg):
        self.errors.append({'ts': round(time.time(), 3), 'where': where, 'message': str(msg)})
        print(f'[aid] ERROR {where}: {msg}')

    # ---- management (called from HTTP threads)
    def install(self, wpk_path):
        """Verify, keep the previous version of the same id as <id>.prev for rollback, swap without restart."""
        stem = os.path.splitext(os.path.basename(wpk_path))[0]
        cur = os.path.join(self.install_dir, stem)
        was_running = False
        with self.lock:
            old = self.models.get(stem)
            if old:
                was_running = old.state == 'running'
                old.stop()
                prev = cur + '.prev'
                shutil.rmtree(prev, ignore_errors=True)
                os.rename(cur, prev)
        try:
            d, _ = pkg.extract(wpk_path, self.install_dir, self.license_key, self.backend_kind, self.target)
        except Exception as e:  # noqa
            if old:   # restore the previous one
                shutil.rmtree(cur, ignore_errors=True); os.rename(cur + '.prev', cur)
                if was_running:
                    old.start()
            self.log_error('install', e); raise
        m = Model(pkg.Loaded(d))
        with self.lock:
            self.models[m.id] = m
        if was_running:
            try:
                self.set_state(m.id, True)
            except Exception as e:  # noqa
                self.log_error('install/start', e)
        return m.info()

    def rollback(self, mid):
        prev = os.path.join(self.install_dir, mid + '.prev')
        if not os.path.isdir(prev):
            raise KeyError('no previous version')
        with self.lock:
            m = self.models[mid]; running = m.state == 'running'; m.stop()
            cur = m.pkg.dir
            shutil.rmtree(cur, ignore_errors=True); os.rename(prev, cur)
            m = Model(pkg.Loaded(cur)); self.models[mid] = m
        if running:
            self.set_state(mid, True)
        return m.info()

    def health(self):
        frame, seq, ts = self.source.get()
        with self.lock:
            models = [m.info() for m in self.models.values()]
        return {'version': __version__, 'backend': self.backend_kind, 'target': self.target,
                'uptime_s': round(time.time() - self.started), 'host': platform.node(),
                'source': {'kind': self.source.src, 'seq': seq, 'frame_age_s': round(time.time() - ts, 2) if ts else None},
                'models': [{k: m[k] for k in ('id', 'state', 'stats', 'error')} for m in models],
                'errors': len(self.errors), 'ok': all(m['state'] != 'error' for m in models) and frame is not None}

    def diag(self):
        return {'health': self.health(), 'errors': list(self.errors), 'recent_events': list(self.events)[-50:],
                'models': self.list(), 'config': {'install_dir': self.install_dir, 'license_key_set': bool(self.license_key),
                                                  'report_url': self.report_url}}

    def set_state(self, mid, run):
        with self.lock:
            m = self.models[mid]
            try:
                (m.start if run else m.stop)()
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
                    m.state = 'error'; m.error = str(e); self.log_error(f'model {m.id}', e); continue
                if ev:
                    did = True; self.publish(ev)
            if not did:
                time.sleep(0.005)

    # ---- subscribers (SSE)
    def publish(self, ev):
        self.events.append(ev)
        data = json.dumps(ev, ensure_ascii=False)
        for q in list(self.subscribers):
            try:
                q.put_nowait(data)
            except queue.Full:
                pass

    def overlay(self):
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
        # draw a model's boxes only if they were computed on this frame or one just before it
        models = [m for m in models if m.last_seq >= target - 1]
        for i, m in enumerate(models):
            col = [(0, 200, 0), (0, 160, 255), (255, 120, 0), (200, 0, 200)][i % 4]
            for o in m.objects:
                x1, y1, x2, y2 = (int(o['box'][0] * w), int(o['box'][1] * h), int(o['box'][2] * w), int(o['box'][3] * h))
                cv2.rectangle(img, (x1, y1), (x2, y2), col, 2)
                cv2.putText(img, f"{o['label']} {o['score']:.2f}", (x1, max(y1 - 4, 12)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, col, 1)
            cv2.putText(img, f"{m.name} {m.stats['infer_ms']} ms", (8, 20 + 18 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.55, col, 2)
        return img


ENGINE: Engine = None
UPLOAD_DIR = None
FEEDBACK_DIR = None


def save_feedback(comment, category='other', contact=''):
    """Bundle: comment + diag + snapshot. Kept on the device; forwarded to the service if --report-url is set."""
    ts = time.strftime('%Y%m%d-%H%M%S')
    d = os.path.join(FEEDBACK_DIR, ts); os.makedirs(d, exist_ok=True)
    diag = ENGINE.diag()
    bundle = {'ts': ts, 'category': category, 'comment': comment, 'contact': contact, 'diag': diag}
    json.dump(bundle, open(os.path.join(d, 'feedback.json'), 'w'), ensure_ascii=False, indent=1)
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
        if p == '/api/models':
            return self._json(ENGINE.list())
        if p == '/api/health':
            return self._json(ENGINE.health())
        if p == '/api/diag':
            return self._json(ENGINE.diag())
        if p == '/api/feedback':
            return self._json(sorted(os.listdir(FEEDBACK_DIR)))
        if p == '/snapshot.jpg':
            img = ENGINE.overlay()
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
                    img = ENGINE.overlay()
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
            if p == '/api/feedback':
                fb = json.loads(body or b'{}')
                if not fb.get('comment', '').strip():
                    return self._json({'error': 'comment required'}, 400)
                return self._json(save_feedback(fb['comment'][:4000], fb.get('category', 'other'), fb.get('contact', '')[:200]))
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
    ap.add_argument('--install-dir', default=os.path.join(os.path.dirname(HERE), 'installed'))
    ap.add_argument('--autostart', action='store_true', help='start every installed model at boot')
    ap.add_argument('--license-key', help='if set, only packages signed with this key install')
    ap.add_argument('--backend', default='onnx'); ap.add_argument('--target', default='pc')
    ap.add_argument('--report-url', help='compile service base URL; feedback bundles are forwarded there')
    ap.add_argument('--feedback-dir', default=None)
    a = ap.parse_args()
    UPLOAD_DIR = os.path.join(a.install_dir, '_uploads'); os.makedirs(UPLOAD_DIR, exist_ok=True)
    src = Source(a.source, a.fps); src.start()
    FEEDBACK_DIR = a.feedback_dir or os.path.join(os.path.dirname(HERE), 'feedback'); os.makedirs(FEEDBACK_DIR, exist_ok=True)
    ENGINE = Engine(src, a.install_dir, a.license_key, a.backend, a.target); ENGINE.report_url = a.report_url
    if a.autostart:
        for m in list(ENGINE.models):
            try:
                ENGINE.set_state(m, True)
            except Exception as e:  # noqa
                print('autostart', m, 'failed:', e)
    ENGINE.start()
    print(f'aid v{__version__}: admin http://localhost:{a.port}/  events /events  stream /stream.mjpg  models={list(ENGINE.models)}')
    ThreadingHTTPServer(('0.0.0.0', a.port), Handler).serve_forever()


if __name__ == '__main__':
    main()
