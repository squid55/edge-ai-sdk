"""Unit checks for the package format, signature, compatibility and YOLO decode. No model, no network.
    python tests/test_pkg.py
"""
import json
import os
import sys
import tempfile
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from wsdk import pkg                                    # noqa: E402
from wsdk.postproc import decode_yolo, Pre, nms         # noqa: E402

CFG = "OPERATION=YOLO\nWIDTH=64\nHEIGHT=32\nCONF_TH=0.5\nIOU_TH=0.5\nC001_TH=80\n"
LABELS = ['person', 'car']
n = 0


def check(cond, msg):
    global n; n += 1
    if not cond:
        print('FAIL', msg); sys.exit(1)
    print('ok  ', msg)


with tempfile.TemporaryDirectory() as td:
    model = os.path.join(td, 'm.bin'); open(model, 'wb').write(b'\x02\x00\x00\x00fake-model')
    out = os.path.join(td, pkg.package_name(2, 'T', 1, 64, 32))
    check(os.path.basename(out) == '002_T_1_64x32.wpk', 'package name convention')
    m = pkg.build(out, model, CFG, LABELS, 'T', 1, 2, backend='vendor_ai', target='nt98566', sign_key='k1', key_id='cust')
    check(set(m['files']) == {'model.bin', 'model.cfg', 'labels.txt'}, 'manifest lists all files')
    check(pkg.verify(out)['signature']['key_id'] == 'cust', 'verify without key passes and keeps signature')
    check(pkg.verify(out, key='k1')['name'] == 'T', 'verify with the right key')
    for kw, why in (({'key': 'k2'}, 'wrong key'), ({'backend': 'onnx'}, 'backend mismatch'), ({'target': 'en683'}, 'target mismatch')):
        try:
            pkg.verify(out, **kw); check(False, why + ' must be rejected')
        except ValueError:
            check(True, why + ' rejected')
    # tamper: rewrite the archive with a changed label file -> hash mismatch
    import tarfile, io
    bad = os.path.join(td, 'bad.wpk')
    with tarfile.open(out) as src, tarfile.open(bad, 'w:gz') as dst:
        for mem in src.getmembers():
            data = src.extractfile(mem).read()
            if mem.name == 'labels.txt':
                data = b'person\ntruck\n'; mem.size = len(data)
            dst.addfile(mem, io.BytesIO(data))
    try:
        pkg.verify(bad); check(False, 'tampered file must be rejected')
    except ValueError:
        check(True, 'tampered file rejected')
    d, _ = pkg.extract(out, td)
    L = pkg.Loaded(d)
    check(L.width == 64 and L.labels == LABELS and L.model_path.endswith('model.bin'), 'Loaded reads cfg/labels/model')
    unsigned = os.path.join(td, '003_U_1_64x32.wpk'); pkg.build(unsigned, model, CFG, LABELS, 'U', 1, 3)
    try:
        pkg.verify(unsigned, key='k1'); check(False, 'unsigned must be rejected when a key is required')
    except ValueError:
        check(True, 'unsigned rejected when key required')

# decode: two overlapping persons (NMS keeps one), one car below its 80% class threshold
cfg = pkg.parse_cfg(CFG)
head = np.zeros((1, 4 + 2, 3), np.float32)
head[0, :, 0] = [32, 16, 20, 10, 0.9, 0.0]
head[0, :, 1] = [33, 16, 20, 10, 0.8, 0.0]
head[0, :, 2] = [10, 10, 8, 8, 0.0, 0.7]
objs = decode_yolo([head], cfg, LABELS, (1, 1, 0, 0), (64, 32))
check(len(objs) == 1 and objs[0]['label'] == 'person' and abs(objs[0]['box'][0] - 22 / 64) < 1e-3, 'YOLO decode + NMS + per-class threshold')
x, geom, size = Pre(cfg)(np.zeros((16, 64, 3), np.uint8))
check(x.shape == (1, 3, 32, 64) and geom[2] == 0 and geom[3] == 8, 'letterbox geometry (pad top 8)')
check(nms(np.array([[0, 0, 1, 1], [0, 0, 1, 1.]]), np.array([.9, .8]), .5) == [0], 'nms')


# INT8 on an opset-12 graph must still produce a loadable model (per-tensor path + load check)
import onnx, tempfile, cv2
from onnx import helper, TensorProto, numpy_helper
from wsdk.toolchains import ToolchainOnnx
with tempfile.TemporaryDirectory() as td:
    w = numpy_helper.from_array(np.random.rand(4, 3, 3, 3).astype(np.float32), 'w')
    g = helper.make_graph([helper.make_node('Conv', ['images', 'w'], ['out'], pads=[1, 1, 1, 1])], 'g',
                          [helper.make_tensor_value_info('images', TensorProto.FLOAT, [1, 3, 32, 64])],
                          [helper.make_tensor_value_info('out', TensorProto.FLOAT, [1, 4, 32, 64])], [w])
    m = helper.make_model(g, opset_imports=[helper.make_opsetid('', 12)]); m.ir_version = 7
    onnx.save(m, f'{td}/m.onnx')
    for i in range(3):
        cv2.imwrite(f'{td}/c{i}.jpg', np.random.randint(0, 255, (32, 64, 3), np.uint8))
    out, info = ToolchainOnnx(calib_dir=td).compile_onnx(f'{td}/m.onnx', cfg, td, quantize=True)
    check(info['quantized'] and any('opset 12' in x for x in info['warnings']), 'opset-12 INT8: per-tensor path, loadable, warned')
    open(f'{td}/bad.onnx', 'w').write('garbage')
    try:
        ToolchainOnnx(calib_dir=td).compile_onnx(f'{td}/bad.onnx', cfg, td, quantize=True); check(False, 'garbage onnx rejected')
    except Exception:
        check(True, 'garbage onnx rejected')

# the model the customer has: names from the model, labels.txt optional, .pt never reaches the ONNX-only service
from wsdk import ptexport
from wsdk.compile_server import CompileError, preflight
def _tiny(names=None):
    g = helper.make_graph([helper.make_node('Identity', ['images'], ['out'])], 'g',
                          [helper.make_tensor_value_info('images', TensorProto.FLOAT, [1, 3, 32, 64])],
                          [helper.make_tensor_value_info('out', TensorProto.FLOAT, [1, 3, 32, 64])])
    m = helper.make_model(g, opset_imports=[helper.make_opsetid('', 13)])
    if names: p = m.metadata_props.add(); p.key = 'names'; p.value = str(dict(enumerate(names)))
    return m.SerializeToString()
_, lb, info = ptexport.prepare(_tiny(['Hardhat', 'NO-Hardhat']), None, 'WIDTH=64\nHEIGHT=32\n')
check(lb == b'Hardhat\nNO-Hardhat\n' and info['labels_from'] == 'model', 'labels taken from the model when labels.txt is not given')
_, _, info = ptexport.prepare(_tiny(['Hardhat', 'NO-Hardhat']), b'NO-Hardhat\nHardhat\n', 'WIDTH=64\nHEIGHT=32\n')
check(info['warning'] and info['labels_from'] == 'file', 'labels.txt in a different order than the model is warned about')
try: ptexport.prepare(_tiny(), None, 'WIDTH=64\nHEIGHT=32\n'); check(False, 'no names anywhere is refused')
except CompileError as e: check('no class names' in e.body['what'], 'no names anywhere is refused')
_fp = ptexport.find_python; ptexport.find_python = lambda: None
try: ptexport.prepare(b'PK\x03\x04x', None, 'WIDTH=64\nHEIGHT=32\n'); check(False, '.pt without Ultralytics explains itself')
except CompileError as e: check('Ultralytics not found' in e.body['what'] and 'yolo export' in e.body['fix'], '.pt without Ultralytics explains itself')
ptexport.find_python = _fp
try: preflight(b'PK\x03\x04x', cfg, 'pc'); check(False, 'service refuses .pt')
except CompileError as e: check('.pt' in e.body['what'], 'service refuses .pt')

# settings follow the model when no settings file is given
_, _, info = ptexport.prepare(_tiny(['a']), None, 'OPERATION=YOLO\nWIDTH=640\nHEIGHT=384\nC000_TH=30\n', cfg_auto=True)
c2 = pkg.parse_cfg(info['cfg'].decode())
check(info['cfg_fitted'] == (64, 32) and c2['WIDTH'] == '64' and c2['HEIGHT'] == '32' and 'C000_TH' not in c2 and c2['OPERATION'] == 'YOLO', 'no --cfg: size taken from the model, per-class overrides dropped')
_, _, info = ptexport.prepare(_tiny(['a']), None, 'OPERATION=YOLO\nWIDTH=640\nHEIGHT=384\nC000_TH=30\n', cfg_auto=False)
check(info['cfg_fitted'] is None and b'C000_TH=30' in info['cfg'], 'a given --cfg is used as it is')
check(pkg.parse_cfg(ptexport.cfg_for('WIDTH=640\nHEIGHT=384\n', 640, 640))['HEIGHT'] == '640', 'cfg_for')
# a vendor converter plugged in as a command: the package carries its output and says the truth about it
from wsdk import compile_server as CS, toolchains as TC
_onnx = _tiny(['a'])
_cfgt = 'OPERATION=YOLO\nWIDTH=64\nHEIGHT=32\n'
_td = tempfile.mkdtemp(); _blob = os.path.join(_td, 'vendor.bin'); open(_blob, 'wb').write(b'NVT' + os.urandom(64))
_out = os.path.join(_td, '040_Dev_1_64x32.wpk'); _f = {'name': 'Dev', 'index': '40', 'version': '1', 'target': 'nt98566', 'quantize': '1', 'eval': '1'}
_files = {'onnx': _onnx, 'cfg': _cfgt.encode(), 'labels': b'a\n'}
_cmd = TC.ToolchainNovatek.cmd; TC.ToolchainNovatek.cmd = None
try: CS.compile_request(dict(_f), dict(_files), _out, None, None, None); check(False, 'a target without a converter is refused with a reason')
except CompileError as e: check('no converter' in e.body['what'] and '--target pc' in e.body['fix'], 'a target without a converter is refused with a reason')
TC.ToolchainNovatek.cmd = 'cp ' + _blob + ' {out}'
_man = CS.compile_request(dict(_f), dict(_files), _out, None, None, None)
_c = _man['compile']
check(_man['target'] == 'nt98566' and _man['backend'] == 'vendor_ai' and 'model.bin' in _man['files'], 'vendor converter output is packaged for its target')
check(_c['verdict']['level'] == 'NOEVAL' and 'nt98566' in _c['verdict']['reason'] and 'ops' not in _c and 'cmd' not in _c and _td not in json.dumps(_man),
      'device package: honest no-verdict reason, no guessed operation table, no local path inside')
try: pkg.verify(_out, None, 'onnx', 'pc'); check(False, 'the simulator refuses a package built for another camera')
except ValueError as e: check('built for nt98566' in str(e), 'the simulator refuses a package built for another camera')
TC.ToolchainNovatek.cmd = 'false'
try: CS.compile_request(dict(_f), dict(_files), _out, None, None, None); check(False, 'a failing converter is reported')
except CompileError as e: check('conversion failed' in e.body['what'], 'a failing converter is reported')
TC.ToolchainNovatek.cmd = _cmd

# head split: one joined output -> boxes and scores, and the decoder gives the same objects from either form
from wsdk.split import split_head, join_outputs
from wsdk import postproc as PP
def _head(nc, n=6, joined=True):
    b = helper.make_node('Identity', ['bx'], ['boxes']); s_ = helper.make_node('Sigmoid', ['sx'], ['scores'])
    nodes = [b, s_] + ([helper.make_node('Concat', ['boxes', 'scores'], ['out'], axis=1)] if joined else [helper.make_node('Add', ['boxes', 'boxes'], ['out'])])
    g = helper.make_graph(nodes, 'g', [helper.make_tensor_value_info('bx', TensorProto.FLOAT, [1, 4, n]), helper.make_tensor_value_info('sx', TensorProto.FLOAT, [1, nc, n])],
                          [helper.make_tensor_value_info('out', TensorProto.FLOAT, [1, 4 + nc if joined else 4, n])])
    return helper.make_model(g, opset_imports=[helper.make_opsetid('', 13)]).SerializeToString()
import onnx as _onnx_mod
for _nc in (1, 4, 80):
    _sb, _si = split_head(_head(_nc))
    _outs = [(o.name, [d.dim_value for d in o.type.tensor_type.shape.dim]) for o in _onnx_mod.load_from_string(_sb).graph.output]
    check(_outs == [('boxes', [1, 4, 6]), ('scores', [1, _nc, 6])] and _si == {'boxes': 'boxes', 'scores': 'scores'}, f'head split gives boxes then scores ({_nc} classes)')
_sb, _why = split_head(_head(3, joined=False))
check(_sb is None and 'Concat' in _why, 'a model that does not end in the joined head is left alone, with the reason')
_rng = np.random.default_rng(0); _bx = _rng.uniform(5, 60, (1, 4, 50)).astype(np.float32); _sc = _rng.uniform(0, 1, (1, 3, 50)).astype(np.float32)
_cfg = {'OPERATION': 'YOLO', 'WIDTH': '64', 'HEIGHT': '64'}; _geom = (1.0, 1.0, 0, 0); _lab = ['a', 'b', 'c']
try:
    _j = PP.decode_yolo([np.concatenate([_bx, _sc], 1)], _cfg, _lab, _geom, (64, 64))
    check(len(_j) > 0 and _j == PP.decode_yolo([_bx, _sc], _cfg, _lab, _geom, (64, 64)) == PP.decode_yolo([_sc, _bx], _cfg, _lab, _geom, (64, 64)),
          'decoder: joined head, split head and split head in the other order give the same objects')
except Exception as e: check(False, f'decoder accepts the split head ({e})')

# camera results: both file forms read to the same objects, and the judgement follows the package thresholds
from wsdk import verify as V
_vd = tempfile.mkdtemp()
open(os.path.join(_vd, 'a.txt'), 'w').write('| ID | Class | Conf | xmin | ymin | xmax | ymax |\n|  5 |     bus      |  89.9% |   195  |   327  |   509  |   520  |\n')
open(os.path.join(_vd, 'a.json'), 'w').write(json.dumps({'detections': [{'box': [195, 327, 509, 520], 'score': 0.899, 'class': 5}]}))
open(os.path.join(_vd, 'b.json'), 'w').write(json.dumps({'objects': [{'box': [0.3047, 0.5109, 0.7953, 0.8125], 'score': 0.899, 'class': 5}]}))
_lab6 = ['p', 'b', 'c', 'm', 'a', 'bus']
_t, _j, _o = (V.read_result(os.path.join(_vd, f), 640, 640, _lab6) for f in ('a.txt', 'a.json', 'b.json'))
check(_t == _j and _t[0]['label'] == 'bus' and abs(_t[0]['box'][0] - 195 / 640) < 1e-6 and all(abs(x - y) < 1e-3 for x, y in zip(_t[0]['box'], _o[0]['box'])),
      'camera results: vendor table, pixel JSON and fraction JSON read to the same object')
check([V.judge({'match_rate': m, 'mean_iou': i})['level'] for m, i in ((0.95, 0.93), (0.95, 0.8), (0.8, 0.95), (0.5, 0.9), (None, None))] == ['PASS', 'WARN', 'WARN', 'FAIL', 'FAIL'],
      'camera results are judged PASS, WARN or FAIL by the same thresholds as a package')

# memory card: of several versions for one slot only the highest is installed, counted as numbers
from wsdk import daemon as D
class _Eng:
    def __init__(self, d): self.install_dir = d; self.calls = []
    def install(self, f): self.calls.append(os.path.basename(f)); return {'id': os.path.basename(f)[:-4]}
    def set_state(self, i, on): pass
    def log_error(self, *a): pass
_sd = tempfile.mkdtemp(); _eng = _Eng(tempfile.mkdtemp())
for _n in ('020_Hat_2_64x32.wpk', '020_Hat_10_64x32.wpk', '021_Vest_1_64x32.wpk', 'notes.wpk'):
    open(os.path.join(_sd, _n), 'w').write('x'); os.utime(os.path.join(_sd, _n), (time.time() - 60, time.time() - 60))
_w = D.SdWatcher(_eng, _sd); _w.scan(); _w.scan()
check(sorted(_eng.calls) == ['020_Hat_10_64x32.wpk', '021_Vest_1_64x32.wpk'], 'memory card: version 10 wins over version 2 of the same slot, each file handled once')
check('newer version' in open(os.path.join(_sd, '020_Hat_2_64x32.result.txt')).read() and open(os.path.join(_sd, 'notes.result.txt')).read().startswith('FAIL'),
      'memory card: the skipped and the misnamed file each get a result file saying why')

# result and failure boxes: closed rectangle at any width
import contextlib, io, types
from wsdk import compile as C
def _box(cols, title, lines):
    _g = C.shutil.get_terminal_size; C.shutil.get_terminal_size = lambda *a: os.terminal_size((cols, 24))
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf): C.box(title, lines)
    finally: C.shutil.get_terminal_size = _g
    return buf.getvalue().rstrip('\n').split('\n')
_long = 'Fix     Check the path. The current folder is ~/site photos/' + '\ud55c\uae00' * 12 + '_' + 'x' * 70
for cols in (40, 60, 80, 120):
    rows = _box(cols, 'Failed: class names do not match the model', ['Why     labels.txt has 80 lines, the model has 2 classes', _long, 'Record  ~/jobs/0123456789ab.json'])
    check(len({C.width(r) for r in rows}) == 1 and rows[0][0] == '\u250c' and rows[0][-1] == '\u2510' and rows[-1][-1] == '\u2518' and all(r[-1] == '\u2502' for r in rows[1:-1]),
          f'box is a closed rectangle at {cols} columns, with a long path and wide characters')
    check(''.join(''.join(r[2:-2] for r in rows[1:-1]).split()).count('x' * 70) == 1, f'nothing is lost when a long path is cut at {cols} columns')
check(C.width(_box(80, 'Package created', ['a'])[0]) <= 80, 'box fits an 80-column terminal')
_a = types.SimpleNamespace(onnx='my model.onnx', labels=None, name='A', index=1, version=3, target='pc', no_quantize=True, no_eval=True, calib="it's/calib", eval=None,
                           cfg=C.DEFAULT_CFG, server=None, install=None, sd=None, out='out dir')
_cl = C.command_line(_a)
import shlex
_p = shlex.split(_cl)
check('my model.onnx' in _p and "it's/calib" in _p and 'out dir' in _p and '--no-eval' in _p and _p[_p.index('--version') + 1] == '3', 'the repeat command survives spaces and quotes in paths and keeps every option')
print(f'{n} checks passed')
