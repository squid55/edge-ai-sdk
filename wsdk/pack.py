"""Pack a model into a .wpk without the compile service (offline).

    python -m wsdk.pack --model yolov8n.onnx --cfg model.cfg --labels labels.txt \
        --name ObjectDetection --index 2 --out ./
"""
import argparse
import os

from . import pkg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model', required=True, help='.onnx (PC) or .bin/.nvtm (camera)')
    ap.add_argument('--cfg', required=True)
    ap.add_argument('--labels', required=True)
    ap.add_argument('--name', required=True, help='letters/digits only')
    ap.add_argument('--index', type=int, default=1)
    ap.add_argument('--version', type=int, default=1)
    ap.add_argument('--backend', default=None, help='onnx | vendor_ai (default from model extension)')
    ap.add_argument('--postproc', help='optional postproc.py (simulator only)')
    ap.add_argument('--prepost', help='your pre/post-processing library built for the camera (prepost.so)')
    ap.add_argument('--prepost-pc', help='the same library built for this PC (prepost.pc.so)')
    ap.add_argument('--out', default='.')
    ap.add_argument('--target', default=None, help='pc | nt98566 | ... (default pc for onnx)')
    ap.add_argument('--sign-key', help='customer secret: signs the package (HMAC-SHA256)')
    ap.add_argument('--key-id', default='default')
    ap.add_argument('--protect', action='store_true', help='encrypt the model with a key made from --sign-key: only a camera with that licence key opens it')
    a = ap.parse_args()
    cfg_text = open(a.cfg).read(); cfg = pkg.parse_cfg(cfg_text)
    labels = [l.strip() for l in open(a.labels) if l.strip()]
    backend = a.backend or ('onnx' if a.model.endswith('.onnx') else 'vendor_ai')
    fn = pkg.package_name(a.index, a.name, a.version, int(cfg['WIDTH']), int(cfg['HEIGHT']))
    out = os.path.join(a.out, fn)
    target = a.target or ('pc' if backend == 'onnx' else 'any')
    m = pkg.build(out, a.model, cfg_text, labels, a.name, a.version, a.index, backend, a.postproc,
                  target=target, sign_key=a.sign_key, key_id=a.key_id, prepost_path=a.prepost, prepost_pc_path=a.prepost_pc, protect=a.protect)
    pkg.verify(out)
    print(out, f"{m['classes']} classes, backend={backend}, target={target}, signed={bool(a.sign_key)}, input {m['input']['width']}x{m['input']['height']}")


if __name__ == '__main__':
    main()
