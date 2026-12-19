"""One command from ONNX to an installed model.

    python -m wsdk.compile --onnx best.onnx --labels labels.txt --name MyModel --index 10 \
        --server http://localhost:8090 --key k-demo-0001 [--install http://camera:8080] [--no-quantize] [--target nt98566]

Names the package by the rule, sends the key, prints the verdict and the job page, refuses to keep an error body as a .wpk,
and optionally installs + starts the model on a device.
"""
import argparse, json, os, sys, urllib.request, urllib.error, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CFG = os.path.join(HERE, '..', 'examples', 'yolov8n_coco.cfg')


def multipart(fields, files):
    b = uuid.uuid4().hex.encode(); out = []
    for k, v in fields.items():
        out += [b'--' + b, f'Content-Disposition: form-data; name="{k}"'.encode(), b'', str(v).encode()]
    for k, path in files.items():
        out += [b'--' + b, f'Content-Disposition: form-data; name="{k}"; filename="{os.path.basename(path)}"'.encode(),
                b'Content-Type: application/octet-stream', b'', open(path, 'rb').read()]
    out += [b'--' + b + b'--', b'']
    return b'\r\n'.join(out), b'multipart/form-data; boundary=' + b


def say_error(j):
    e = j.get('error', j)
    print(f"실패: {e.get('what')}\n  이유: {e.get('why')}\n  조치: {e.get('fix')}", file=sys.stderr)
    if e.get('job_url'):
        print(f"  잡 페이지: {e['job_url']}", file=sys.stderr)
    sys.exit(2)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--onnx', required=True); ap.add_argument('--labels', required=True, help='one class per line')
    ap.add_argument('--cfg', default=DEFAULT_CFG, help='input/normalisation/output config (default: YOLOv8 640x384)')
    ap.add_argument('--name', required=True, help='letters/digits only'); ap.add_argument('--index', type=int, required=True, help='3-digit slot on the device')
    ap.add_argument('--version', type=int, default=1); ap.add_argument('--target', default='pc')
    ap.add_argument('--no-quantize', action='store_true'); ap.add_argument('--no-eval', action='store_true')
    ap.add_argument('--server', default=os.environ.get('WSDK_SERVER', 'http://localhost:8090'))
    ap.add_argument('--key', default=os.environ.get('WSDK_API_KEY'), help='API key (or env WSDK_API_KEY)')
    ap.add_argument('--out', default='out'); ap.add_argument('--install', help='device URL, e.g. http://192.168.10.105:8080: install and start')
    a = ap.parse_args()
    if not a.key:
        sys.exit('API 키가 필요합니다: --key 또는 WSDK_API_KEY')
    fields = {'name': a.name, 'index': a.index, 'version': a.version, 'target': a.target,
              'quantize': '0' if a.no_quantize else '1', 'eval': '0' if a.no_eval else '1'}
    body, ctype = multipart(fields, {'onnx': a.onnx, 'cfg': a.cfg, 'labels': a.labels})
    req = urllib.request.Request(a.server.rstrip('/') + '/compile', data=body, method='POST',
                                 headers={'Content-Type': ctype.decode(), 'X-Api-Key': a.key})
    print(f"컴파일 요청 → {a.server} ({os.path.getsize(a.onnx)//1024} KB, 대상 {a.target}, INT8 {'아니오' if a.no_quantize else '예'})", flush=True)
    try:
        with urllib.request.urlopen(req, timeout=1800) as r:
            data = r.read(); h = r.headers
    except urllib.error.HTTPError as e:
        try:
            say_error(json.loads(e.read().decode()))
        except json.JSONDecodeError:
            sys.exit(f'HTTP {e.code}')
    except urllib.error.URLError as e:
        sys.exit(f'서비스에 연결할 수 없음: {a.server} ({e.reason})')
    fn = h.get('Content-Disposition', '').split('filename="')[-1].rstrip('"') or f'{a.index:03d}_{a.name}_{a.version}.wpk'
    os.makedirs(a.out, exist_ok=True); path = os.path.join(a.out, fn); open(path, 'wb').write(data)
    man = json.loads(h.get('X-Manifest', '{}')); c = man.get('compile', {}); v = c.get('verdict', {})
    print(f"패키지: {path} ({len(data)//1024} KB)")
    print(f"판정: {v.get('level')} — {v.get('reason')}")
    for w in c.get('warnings') or []:
        print(f"주의: {w}")
    if c.get('report'):
        r = c['report']; print(f"속도: FP32 {r.get('ref_ms')} ms → 패키지 {r.get('test_ms')} ms, 박스 일치율 {r.get('match_rate')} (PC 기준)")
    print(f"잡 페이지: {h.get('X-Job-Url')}")
    if v.get('level') == 'FAIL':
        print('판정 FAIL: 설치하지 않습니다. --no-quantize 로 다시 시도하세요.', file=sys.stderr); sys.exit(3)
    if a.install:
        dev = a.install.rstrip('/')
        try:
            rq = urllib.request.Request(f'{dev}/api/upload?name={fn}', data=data, method='POST')
            j = json.loads(urllib.request.urlopen(rq, timeout=120).read().decode())
            if j.get('error'):
                sys.exit(f"설치 실패: {j['error']}")
            mid = j['id']
            j = json.loads(urllib.request.urlopen(urllib.request.Request(f'{dev}/api/models/{mid}/start', method='POST'), timeout=60).read().decode())
            print(f"장치 {dev}: {mid} {j.get('state')}{' — ' + j['error'] if j.get('error') else ''}\n라이브: {dev}/#live")
        except urllib.error.URLError as e:
            sys.exit(f'장치에 연결할 수 없음: {dev} ({getattr(e, "reason", e)})')


if __name__ == '__main__':
    main()
