"""Take the model the customer actually has. A PyTorch .pt (Ultralytics) is exported to ONNX on this PC, and class
names are read from the model, so labels.txt is optional and its order cannot be wrong.

The export runs in a separate Python that has Ultralytics (the customer's training environment): the single-file
program does not carry PyTorch. A .pt file is a pickle and runs code when opened, so this is only done locally,
never by the hosted service.
"""
import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile

from .compile_server import CompileError

MANUAL = 'yolo export model=best.pt format=onnx imgsz={h},{w} opset=13'
_SCRIPT = r'''
import sys, json
pt, meta, h, w = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
import ultralytics
from ultralytics import YOLO
m = YOLO(pt)
info = {'task': m.task, 'names': [str(m.names[i]) for i in sorted(m.names)], 'ultralytics': ultralytics.__version__}
if m.task == 'detect':
    info['onnx'] = str(m.export(format='onnx', imgsz=[h, w], opset=13, dynamic=False, simplify=False, nms=False))
json.dump(info, open(meta, 'w'))
'''


def is_pt(data):
    return data[:2] == b'PK' or data[:1] == b'\x80'      # torch zip archive, or a legacy pickle


def _env():
    env = dict(os.environ)
    if getattr(sys, 'frozen', False):                      # do not leak the bundled libraries into another Python
        orig = env.pop('LD_LIBRARY_PATH_ORIG', None); env.pop('LD_LIBRARY_PATH', None)
        if orig: env['LD_LIBRARY_PATH'] = orig
    env.setdefault('YOLO_VERBOSE', 'false')
    return env


def find_python():
    """An interpreter that can import ultralytics, or None."""
    cands = [os.environ.get('WSDK_PT_PYTHON')]
    if not getattr(sys, 'frozen', False): cands.append(sys.executable)
    yolo = shutil.which('yolo')
    if yolo:
        try:
            first = open(yolo, 'rb').readline().decode(errors='replace').strip()
            if first.startswith('#!'): cands.append(first[2:].split()[0])
        except OSError: pass
    cands += [shutil.which('python3'), shutil.which('python')]
    seen = set()
    for py in cands:
        if not py or py in seen: continue
        seen.add(py)
        try:
            r = subprocess.run([py, '-c', "import importlib.util,sys;sys.exit(0 if importlib.util.find_spec('ultralytics') else 1)"],
                               env=_env(), capture_output=True, timeout=30)
            if r.returncode == 0: return py
        except (OSError, subprocess.TimeoutExpired): pass
    return None


def export_pt(pt_bytes, width, height):
    """-> (onnx_bytes, names, info). Raises CompileError with what/why/fix."""
    manual = MANUAL.format(h=height, w=width)
    py = find_python()
    if not py:
        raise CompileError('.pt를 변환할 도구가 없음 / Ultralytics not found', 'Ultralytics가 설치된 파이썬을 이 PC에서 찾지 못했습니다',
                           f'모델을 학습한 환경(venv·conda)을 켠 터미널에서 다시 실행하거나 pip install ultralytics. 직접 내보내려면: {manual}')
    work = tempfile.mkdtemp(prefix='wisecon-pt-'); code = tempfile.mkdtemp(prefix='wisecon-ptx-')
    try:
        pt = os.path.join(work, 'model.pt'); meta = os.path.join(work, 'meta.json'); script = os.path.join(code, 'export.py')
        open(pt, 'wb').write(pt_bytes); open(script, 'w').write(_SCRIPT)
        try:
            r = subprocess.run([py, script, pt, meta, str(height), str(width)], cwd=work, env=_env(), capture_output=True, timeout=900)
        except subprocess.TimeoutExpired:
            raise CompileError('.pt 변환 시간 초과 / export timed out', '15분 안에 끝나지 않았습니다', f'직접 내보낸 뒤 .onnx를 주세요: {manual}')
        if r.returncode != 0 or not os.path.isfile(meta):
            lines = r.stderr.decode(errors='replace').strip().splitlines() or ['(출력 없음)']
            errs = [l for l in lines if l.split(':')[0].strip().endswith(('Error', 'Exception'))]
            tail = (errs or lines)[-1].strip()[:200]
            raise CompileError('.pt를 열지 못함 / cannot load .pt', tail,
                               f'Ultralytics로 학습한 .pt인지 확인하세요. 다른 프레임워크면 ONNX로 내보낸 파일을 주세요 ({manual})')
        info = json.load(open(meta))
        if info.get('task') != 'detect':
            raise CompileError('검출 모델이 아님 / not a detection model', f"이 모델의 종류: {info.get('task')}",
                               '이 버전은 객체 검출(detect) 모델만 받습니다')
        return open(info['onnx'], 'rb').read(), info['names'], {'ultralytics': info.get('ultralytics'), 'python': py}
    finally:
        shutil.rmtree(work, ignore_errors=True); shutil.rmtree(code, ignore_errors=True)


def onnx_names(onnx_bytes):
    """Class names an Ultralytics export stores in the ONNX metadata, or None."""
    try:
        import onnx
        m = onnx.load_from_string(onnx_bytes)
        for p in m.metadata_props:
            if p.key == 'names':
                d = ast.literal_eval(p.value)
                return [str(d[k]) for k in sorted(d)] if isinstance(d, dict) else [str(x) for x in d]
    except Exception:  # noqa
        pass
    return None


def onnx_size(onnx_bytes):
    """(width, height) of a static NCHW image input, or None."""
    try:
        import onnx
        m = onnx.load_from_string(onnx_bytes)
        init = {i.name for i in m.graph.initializer}
        ins = [i for i in m.graph.input if i.name not in init]
        d = [x.dim_value for x in ins[0].type.tensor_type.shape.dim]
        if len(ins) == 1 and len(d) == 4 and d[2] > 0 and d[3] > 0: return d[3], d[2]
    except Exception:  # noqa
        pass
    return None


def cfg_for(cfg_text, width, height):
    """The built-in settings with the model's own input size. Per-class overrides are dropped: they belong to one model."""
    out = [f'# Settings written by wisecon for this model ({width}x{height}). Give your own file with --cfg to change them.']
    for line in cfg_text.splitlines():
        key = line.split('=', 1)[0].strip().upper()
        if line.lstrip().startswith('#') or (key.startswith('C') and key.endswith('_TH') and key[1:-3].isdigit()): continue
        out.append(f'WIDTH={width}' if key == 'WIDTH' else f'HEIGHT={height}' if key == 'HEIGHT' else line)
    return '\n'.join(out) + '\n'


def prepare(model_bytes, labels_bytes, cfg_text, cfg_auto=False):
    """What every local front end does first. -> (onnx_bytes, labels_bytes, info)
    info: source ('pt'|'onnx'), labels_from ('file'|'model'), names, warning (labels.txt disagrees with the model),
    cfg (bytes to package), cfg_fitted ((w, h) when the settings were fitted to the model), cfg_note.
    cfg_auto: the user gave no settings file, so the size follows the model instead of failing on a mismatch."""
    from . import pkg
    info = {'source': 'onnx', 'labels_from': 'file', 'warning': None, 'cfg': cfg_text.encode(), 'cfg_fitted': None, 'cfg_note': None}
    names = None
    if is_pt(model_bytes):
        cfg = pkg.parse_cfg(cfg_text)
        model_bytes, names, ex = export_pt(model_bytes, int(cfg.get('WIDTH', 640)), int(cfg.get('HEIGHT', 384)))
        info.update(source='pt', **ex)
    else:
        names = onnx_names(model_bytes)
    size = onnx_size(model_bytes) if cfg_auto else None
    if size:                                   # no settings file given: the built-in ones, at this model's size
        w, h = size; cfg = pkg.parse_cfg(cfg_text)
        info['cfg'] = cfg_for(cfg_text, w, h).encode()
        if size != (int(cfg.get('WIDTH', 0)), int(cfg.get('HEIGHT', 0))):
            info['cfg_fitted'] = size
            if w * 9 < h * 16 * 0.9:      # clearly taller than camera video (16:9)
                info['cfg_note'] = f'입력 {w}×{h}은 16:9 영상보다 세로가 길어 약 {round((1 - (w * 9 / 16) / h) * 100)}%가 여백입니다. imgsz={int(round(w * 9 / 16 / 32 + 0.49)) * 32},{w}로 내보내면 더 빠릅니다'
    given = [l.strip() for l in labels_bytes.decode(errors='replace').splitlines() if l.strip()] if labels_bytes else []
    if not given:
        if not names:
            raise CompileError('클래스 이름이 없음 / no class names', '모델 안에 클래스 이름이 없고 labels.txt도 주지 않았습니다',
                               '학습 data.yaml의 names 순서대로 한 줄에 하나씩 적은 labels.txt를 주세요 (--labels)')
        labels_bytes = ('\n'.join(names) + '\n').encode(); info['labels_from'] = 'model'; given = names
    elif names and len(names) == len(given) and [n.lower() for n in names] != [g.lower() for g in given]:
        info['warning'] = f"labels.txt({', '.join(given[:4])}…)가 모델에 들어 있는 이름({', '.join(names[:4])}…)과 다릅니다. 순서를 확인하세요"
    info['names'] = given
    return model_bytes, labels_bytes, info
