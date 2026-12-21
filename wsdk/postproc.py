"""Pre-processing (letterbox, normalise) and output decoding (YOLO heads, NMS).

Objects are dicts: {'box': [x1,y1,x2,y2] in 0..1 of the ORIGINAL frame,
'score': float, 'class': int, 'label': str}. Everything downstream (metadata
stream, overlay, rules) works in that normalised space, so the camera's
stream resolution never matters.
"""
import importlib.util

import cv2
import numpy as np

from .pkg import cfg_get


class Pre:
    def __init__(self, cfg):
        self.w = int(cfg['WIDTH']); self.h = int(cfg['HEIGHT'])
        self.fmt = cfg_get(cfg, 'INPUT_FORMAT', 'RGB').upper()
        self.scale = cfg_get(cfg, 'INPUT_SCALE', 1 / 255, float)
        self.mean = np.array([float(v) for v in cfg_get(cfg, 'INPUT_MEAN', '0,0,0').split(',')], np.float32)
        self.letterbox = cfg_get(cfg, 'LETTERBOX', '1') == '1'

    def __call__(self, bgr):
        """bgr: HxWx3 uint8. Returns (x NCHW float32, geometry for un-mapping)."""
        ih, iw = bgr.shape[:2]
        if self.letterbox:
            s = min(self.h / ih, self.w / iw)
            nh, nw = max(1, round(ih * s)), max(1, round(iw * s))
            top, left = (self.h - nh) // 2, (self.w - nw) // 2
            canvas = np.full((self.h, self.w, 3), 114, np.uint8)
            canvas[top:top + nh, left:left + nw] = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
            geom = (s, s, left, top)
        else:
            canvas = cv2.resize(bgr, (self.w, self.h), interpolation=cv2.INTER_LINEAR)
            geom = (self.w / iw, self.h / ih, 0, 0)
        img = canvas if self.fmt == 'BGR' else cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB)
        x = img.astype(np.float32) * self.scale - self.mean
        return x.transpose(2, 0, 1)[None], geom, (iw, ih)


def nms(boxes, scores, thr):
    order, keep = np.argsort(-scores, kind='stable'), []        # equal scores (common after INT8): the earlier candidate wins, on every run
    while order.size:
        i = order[0]; keep.append(i)
        if order.size == 1:
            break
        r = order[1:]
        xx1 = np.maximum(boxes[i, 0], boxes[r, 0]); yy1 = np.maximum(boxes[i, 1], boxes[r, 1])
        xx2 = np.minimum(boxes[i, 2], boxes[r, 2]); yy2 = np.minimum(boxes[i, 3], boxes[r, 3])
        inter = np.clip(xx2 - xx1, 0, None) * np.clip(yy2 - yy1, 0, None)
        a = lambda b: (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
        iou = inter / (a(boxes[[i]]) + a(boxes[r]) - inter + 1e-9)
        order = r[iou < thr]
    return keep


def _to_objects(b, sc, cls, geom, size, labels, cfg):
    sx, sy, dx, dy = geom; iw, ih = size
    out = []
    thr = {}
    for k, v in cfg.items():
        if k.startswith('C') and k.endswith('_TH') and k[1:4].isdigit():
            thr[int(k[1:4])] = float(v) / 100
    maxn = cfg_get(cfg, 'MAX_OBJECTS', 64, int)
    for bb, s, c in zip(b, sc, cls):
        c = int(c)
        if s < thr.get(c, 0):
            continue
        x1 = (bb[0] - dx) / sx / iw; y1 = (bb[1] - dy) / sy / ih
        x2 = (bb[2] - dx) / sx / iw; y2 = (bb[3] - dy) / sy / ih
        out.append({'box': [round(float(np.clip(v, 0, 1)), 4) for v in (x1, y1, x2, y2)],
                    'score': round(float(s), 4), 'class': c,
                    'label': labels[c] if c < len(labels) else str(c)})
        if len(out) >= maxn:
            break
    return out


def decode_yolo(outputs, cfg, labels, geom, size):
    """Ultralytics raw head (1, 4+nc, N): cx,cy,w,h + class scores. Class-wise NMS.
    Also takes the split form, two outputs (boxes, scores), which camera converters produce."""
    from .split import join_outputs
    p = join_outputs(outputs)[0].T
    conf = cfg_get(cfg, 'CONF_TH', 0.25, float); iou = cfg_get(cfg, 'IOU_TH', 0.45, float)
    cls = p[:, 4:].argmax(1); sc = p[np.arange(len(p)), 4 + cls]
    m = sc >= conf; p, cls, sc = p[m], cls[m], sc[m]
    if not len(p):
        return []
    xy, wh = p[:, :2], p[:, 2:4]
    b = np.concatenate([xy - wh / 2, xy + wh / 2], 1)
    keep = []
    for c in np.unique(cls):
        idx = np.where(cls == c)[0]
        keep += list(idx[nms(b[idx], sc[idx], iou)])
    keep = np.array(sorted(keep, key=lambda k: -sc[k]), int)
    return _to_objects(b[keep], sc[keep], cls[keep], geom, size, labels, cfg)


def decode_yolo_nms(outputs, cfg, labels, geom, size):
    """Model with NMS inside (yolo26 and 'nms=True' exports): (1, N, 6) x1,y1,x2,y2,score,cls."""
    o = outputs[0][0]
    conf = cfg_get(cfg, 'CONF_TH', 0.25, float)
    o = o[o[:, 4] >= conf]
    return _to_objects(o[:, :4], o[:, 4], o[:, 5], geom, size, labels, cfg)


DECODERS = {'YOLO': decode_yolo, 'YOLO_NMS': decode_yolo_nms}


def open_processing(loaded, target='pc', log=None):
    """(pre, decode, close) for a package on this PC. The vendor library (prepost.pc.so) is used when the package has one:
    its wpp_postprocess always, its wpp_preprocess if it exports one. Otherwise the built-in steps, by model.cfg."""
    if loaded.prepost_pc_path:
        from .prepost import Plugin
        p = Plugin(loaded.prepost_pc_path, loaded.cfg, loaded.labels, loaded.dir, target, log)
        return (p.pre if p.has_pre else Pre(loaded.cfg)), p.decode, p.close
    if loaded.cfg['OPERATION'].upper() == 'CUSTOM' and loaded.prepost_path:
        raise ValueError('this package holds the camera build of its library only (prepost.so). On a PC it needs prepost.pc.so')
    return Pre(loaded.cfg), load_decoder(loaded.cfg, loaded.postproc_path), (lambda: None)


def load_decoder(cfg, postproc_path):
    op = cfg['OPERATION'].upper()
    if op == 'CUSTOM' or postproc_path:
        if not postproc_path:
            raise ValueError('OPERATION=CUSTOM needs a pre/post-processing library in the package (prepost.pc.so on a PC)')
        spec = importlib.util.spec_from_file_location('wpk_postproc', postproc_path)
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        return mod.decode   # decode(outputs, cfg, labels, geom, size) -> objects
    if op not in DECODERS:
        raise ValueError(f'unknown OPERATION {op}')
    return DECODERS[op]
