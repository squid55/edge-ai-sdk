"""Vendor pre/post-processing library (include/wisecon_prepost.h, ABI 1), loaded on this PC.

A package may carry the vendor's own code for turning a frame into the model input and the model
outputs into boxes: prepost.so for the camera, prepost.pc.so for this PC. This module checks the two
files when a package is built, and runs prepost.pc.so for the verdict and in the simulator.

On this PC the library runs inside the tool's own process. A camera runs it in a process of its own.
"""
import ctypes as C
import os
import platform
import struct

import numpy as np

from .pkg import cfg_get

ABI = 1
CAMERA_FILE, PC_FILE = 'prepost.so', 'prepost.pc.so'
REQUIRED = ('wpp_abi_version', 'wpp_create', 'wpp_postprocess', 'wpp_destroy')
MACHINES = {3: 'x86 (32-bit)', 8: 'MIPS', 40: 'ARM (32-bit)', 62: 'x86-64', 183: 'ARM (64-bit)', 243: 'RISC-V'}
HOST_MACHINE = {'x86_64': 62, 'amd64': 62, 'aarch64': 183, 'arm64': 183, 'armv7l': 40, 'riscv64': 243}.get(platform.machine().lower())
ERRORS = {-1: 'bad argument or unexpected output shape', -2: 'a setting in model.cfg is missing or invalid', -3: 'out of memory',
          -4: 'frame format or output type not handled', -5: 'internal error'}
FMT = {'NV12': 1, 'RGB_PLANAR': 2, 'BGR_PLANAR': 3, 'RGB_PACKED': 4, 'BGR_PACKED': 5, 'GRAY': 6}
FLAG_RAW_OUTPUTS, FLAG_HAS_TRACKING = 1, 2


class PrepostError(ValueError):
    pass


def inspect(path):
    """Read the ELF header of a library. Returns {'machine': int, 'machine_name': str, 'missing': [function names]}."""
    with open(path, 'rb') as f:
        data = f.read()
    if data[:4] != b'\x7fELF' or len(data) < 20:
        raise PrepostError(f'{os.path.basename(path)} is not a shared library (.so) file')
    little = data[5] == 1
    e_type, e_machine = struct.unpack('<HH' if little else '>HH', data[16:20])
    if e_type != 3:
        raise PrepostError(f'{os.path.basename(path)} is not a shared library: build it with -shared -fPIC')
    missing = [fn for fn in REQUIRED if b'\x00' + fn.encode() + b'\x00' not in data]
    return {'machine': e_machine, 'machine_name': MACHINES.get(e_machine, f'machine type {e_machine}'), 'missing': missing}


def check_files(target, camera_path, pc_path):
    """The rules for the two builds of one library, checked before anything is converted. Raises PrepostError (what is wrong, and how to fix it)."""
    if not camera_path and not pc_path:
        return None
    if not pc_path:
        raise PrepostError('the PC build of the library is missing. The verdict runs on this PC, so the package needs prepost.pc.so too: '
                           'build the same source with this PC\'s compiler and pass it with --prepost-pc')
    if target not in ('pc', 'any') and not camera_path:
        raise PrepostError(f'the camera build of the library is missing. A package for {target} needs prepost.so built with the camera\'s compiler: pass it with --prepost')
    if target == 'pc' and camera_path:
        raise PrepostError('--prepost is the camera build, and this package is for the PC simulator. Leave --prepost out, or choose the camera with --target')
    info = {}
    for role, path in (('pc', pc_path), ('camera', camera_path)):
        if not path:
            continue
        i = inspect(path); info[role] = i['machine_name']
        if i['missing']:
            raise PrepostError(f"{os.path.basename(path)} does not export {', '.join(i['missing'])}. Mark the functions WPP_EXPORT, as in include/wisecon_prepost.h")
        if role == 'pc' and HOST_MACHINE and i['machine'] != HOST_MACHINE:
            raise PrepostError(f"{os.path.basename(path)} is built for {i['machine_name']}, and this PC is {MACHINES[HOST_MACHINE]}. Build the PC copy with this PC's compiler")
        if role == 'camera' and i['machine'] in (3, 62):
            raise PrepostError(f"{os.path.basename(path)} is built for a PC ({i['machine_name']}), not for the camera. Build it with the camera's compiler (CROSS_COMPILE)")
    return info


# ---- the structures of wisecon_prepost.h ---------------------------------------------------------------------------

class Image(C.Structure):
    _fields_ = [('struct_size', C.c_uint32), ('format', C.c_int), ('width', C.c_int32), ('height', C.c_int32),
                ('plane', C.POINTER(C.c_uint8) * 3), ('stride', C.c_int32 * 3), ('timestamp_us', C.c_uint64), ('sequence', C.c_uint32)]


class Geometry(C.Structure):
    _fields_ = [('scale_x', C.c_float), ('scale_y', C.c_float), ('pad_x', C.c_float), ('pad_y', C.c_float),
                ('frame_width', C.c_int32), ('frame_height', C.c_int32), ('input_width', C.c_int32), ('input_height', C.c_int32)]


class Tensor(C.Structure):
    _fields_ = [('struct_size', C.c_uint32), ('name', C.c_char_p), ('dtype', C.c_int), ('ndim', C.c_int32), ('dims', C.c_int32 * 6),
                ('data', C.c_void_p), ('scale', C.c_float), ('zero_point', C.c_int32)]


class Object(C.Structure):
    _fields_ = [('x1', C.c_float), ('y1', C.c_float), ('x2', C.c_float), ('y2', C.c_float), ('score', C.c_float),
                ('class_id', C.c_int32), ('track_id', C.c_int32), ('reserved', C.c_uint32 * 4)]


LOG_FN = C.CFUNCTYPE(None, C.c_void_p, C.c_int, C.c_char_p)


class Config(C.Structure):
    _fields_ = [('struct_size', C.c_uint32), ('n_cfg', C.c_int32), ('cfg_keys', C.POINTER(C.c_char_p)), ('cfg_values', C.POINTER(C.c_char_p)),
                ('n_labels', C.c_int32), ('labels', C.POINTER(C.c_char_p)), ('input_width', C.c_int32), ('input_height', C.c_int32),
                ('input_format', C.c_int), ('package_dir', C.c_char_p), ('target', C.c_char_p), ('log', LOG_FN), ('log_ctx', C.c_void_p)]


class Info(C.Structure):
    _fields_ = [('struct_size', C.c_uint32), ('vendor', C.c_char_p), ('version', C.c_char_p), ('flags', C.c_uint32), ('max_objects', C.c_int32)]


def _strings(items):
    arr = (C.c_char_p * max(1, len(items)))(*[s.encode() for s in items])
    return arr


class Plugin:
    """One loaded library serving one model. pre() and decode() have the shapes of postproc.Pre and the built-in decoders."""

    def __init__(self, so_path, cfg, labels, package_dir=None, target='pc', log=None):
        self.path = so_path; self.cfg = cfg; self.labels = labels; self.ctx = C.c_void_p(); self.messages = []
        name = os.path.basename(so_path)
        try:
            self.lib = lib = C.CDLL(os.path.abspath(so_path))
        except OSError as e:
            raise PrepostError(f'{name} cannot be loaded on this PC: {e}')
        for fn in REQUIRED:
            if not hasattr(lib, fn):
                raise PrepostError(f'{name} does not export {fn}')
        lib.wpp_abi_version.restype = C.c_uint32
        got = lib.wpp_abi_version()
        if got != ABI:
            raise PrepostError(f'{name} is built for interface version {got}, and this tool uses version {ABI}. Build it again with the wisecon_prepost.h of this SDK')
        lib.wpp_create.argtypes = [C.POINTER(Config), C.POINTER(Info), C.POINTER(C.c_void_p)]; lib.wpp_create.restype = C.c_int
        lib.wpp_postprocess.argtypes = [C.c_void_p, C.POINTER(Tensor), C.c_int32, C.POINTER(Geometry), C.POINTER(Object), C.c_int32, C.POINTER(C.c_int32)]
        lib.wpp_postprocess.restype = C.c_int
        lib.wpp_destroy.argtypes = [C.c_void_p]; lib.wpp_destroy.restype = None
        self.has_pre = hasattr(lib, 'wpp_preprocess')
        if self.has_pre:
            lib.wpp_preprocess.argtypes = [C.c_void_p, C.POINTER(Image), C.POINTER(Image), C.POINTER(Geometry)]; lib.wpp_preprocess.restype = C.c_int

        self.w = int(cfg['WIDTH']); self.h = int(cfg['HEIGHT'])
        self.bgr = cfg_get(cfg, 'INPUT_FORMAT', 'RGB').upper() == 'BGR'
        self.scale = cfg_get(cfg, 'INPUT_SCALE', 1 / 255, float)
        self.mean = np.array([float(v) for v in cfg_get(cfg, 'INPUT_MEAN', '0,0,0').split(',')], np.float32).reshape(3, 1, 1)
        sink = log or (lambda level, msg: None)

        def on_log(_ctx, level, msg):
            text = (msg or b'').decode('utf-8', 'replace'); self.messages.append((level, text)); del self.messages[:-50]; sink(level, text)
        self._log = LOG_FN(on_log)                       # kept alive for as long as the library may call it
        keys = list(cfg)
        self._keep = (_strings(keys), _strings([str(cfg[k]) for k in keys]), _strings(labels))
        conf = Config(C.sizeof(Config), len(keys), self._keep[0], self._keep[1], len(labels), self._keep[2], self.w, self.h,
                      FMT['BGR_PLANAR' if self.bgr else 'RGB_PLANAR'], (package_dir or os.path.dirname(os.path.abspath(so_path))).encode(),
                      target.encode(), self._log, None)
        info = Info(C.sizeof(Info))
        rc = lib.wpp_create(C.byref(conf), C.byref(info), C.byref(self.ctx))
        if rc != 0 or not self.ctx:
            self.ctx = C.c_void_p()
            raise PrepostError(f'{name}: wpp_create failed, {self._why(rc)}')
        self.vendor = (info.vendor or b'').decode('utf-8', 'replace'); self.version = (info.version or b'').decode('utf-8', 'replace')
        self.flags = info.flags
        self.max_objects = info.max_objects if info.max_objects > 0 else cfg_get(cfg, 'MAX_OBJECTS', 64, int)
        self._objects = (Object * self.max_objects)()

    def _why(self, rc):
        last = next((m for lv, m in reversed(self.messages) if lv <= 1), None)
        return f"{ERRORS.get(rc, 'error')} (code {rc})" + (f': {last}' if last else '')

    def pre(self, bgr):
        """bgr: HxWx3 uint8 as the simulator reads frames. Returns (x NCHW float32, geometry, frame size), like postproc.Pre."""
        ih, iw = bgr.shape[:2]
        src_buf = np.ascontiguousarray(bgr, np.uint8)
        dst_buf = np.empty((3, self.h, self.w), np.uint8)
        u8 = C.POINTER(C.c_uint8)
        src = Image(C.sizeof(Image), FMT['BGR_PACKED'], iw, ih)
        src.plane[0] = src_buf.ctypes.data_as(u8); src.stride[0] = iw * 3
        dst = Image(C.sizeof(Image), FMT['BGR_PLANAR' if self.bgr else 'RGB_PLANAR'], self.w, self.h)
        for k in range(3):
            dst.plane[k] = dst_buf[k].ctypes.data_as(u8); dst.stride[k] = self.w
        g = Geometry()
        rc = self.lib.wpp_preprocess(self.ctx, C.byref(src), C.byref(dst), C.byref(g))
        if rc != 0:
            raise PrepostError(f'{os.path.basename(self.path)}: wpp_preprocess failed, {self._why(rc)}')
        if g.scale_x <= 0 or g.scale_y <= 0:
            raise PrepostError(f'{os.path.basename(self.path)}: wpp_preprocess did not fill the geometry (scale is {g.scale_x}, {g.scale_y})')
        x = dst_buf.astype(np.float32) * self.scale - self.mean
        return x[None], (g.scale_x, g.scale_y, g.pad_x, g.pad_y), (iw, ih)

    def decode(self, outputs, cfg=None, labels=None, geom=None, size=None):
        """outputs: list of numpy arrays. Returns objects as dicts, like the built-in decoders."""
        labels = labels if labels is not None else self.labels
        keep = [np.ascontiguousarray(o, np.float32) for o in outputs]
        tensors = (Tensor * len(keep))()
        for t, a in zip(tensors, keep):
            if a.ndim > 6:
                raise PrepostError(f'an output has {a.ndim} dimensions; the interface carries up to 6')
            t.struct_size = C.sizeof(Tensor); t.name = b''; t.dtype = 1; t.ndim = a.ndim
            for k, d in enumerate(a.shape):
                t.dims[k] = d
            t.data = a.ctypes.data; t.scale = 1.0; t.zero_point = 0
        sx, sy, dx, dy = geom; iw, ih = size
        g = Geometry(sx, sy, dx, dy, iw, ih, self.w, self.h)
        n = C.c_int32(0)
        rc = self.lib.wpp_postprocess(self.ctx, tensors, len(keep), C.byref(g), self._objects, self.max_objects, C.byref(n))
        if rc != 0:
            raise PrepostError(f'{os.path.basename(self.path)}: wpp_postprocess failed, {self._why(rc)}')
        if not 0 <= n.value <= self.max_objects:
            raise PrepostError(f'{os.path.basename(self.path)}: wpp_postprocess reported {n.value} objects, and the buffer holds {self.max_objects}')
        out = []
        for o in self._objects[:n.value]:
            c = int(o.class_id)
            obj = {'box': [round(float(min(1.0, max(0.0, v))), 4) for v in (o.x1, o.y1, o.x2, o.y2)],
                   'score': round(float(o.score), 4), 'class': c, 'label': labels[c] if 0 <= c < len(labels) else str(c)}
            if self.flags & FLAG_HAS_TRACKING and o.track_id >= 0:
                obj['track'] = int(o.track_id)
            out.append(obj)
        return out

    def close(self):
        if self.ctx:
            self.lib.wpp_destroy(self.ctx); self.ctx = C.c_void_p()

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa
            pass
