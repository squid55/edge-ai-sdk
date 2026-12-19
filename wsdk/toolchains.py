"""Toolchain registry: target name -> class that turns ONNX into the device model.

Vendor independence lives here and in camera/backend_*.c. Adding a chip means
one class here (ONNX -> vendor blob) and one backend .c on the camera; the
package format, compile API, daemon, UI and metadata do not change.

    target      backend      toolchain (where it runs)                        status
    pc          onnx         onnxruntime, optional INT8 QDQ                    working
    nt98566 ... vendor_ai    Novatek converter (SDK tool, Linux CLI)           stub: fill cmd when SDK arrives
    nt9869x     vendor_ai3   Novatek CNN3.0 converter                          stub
    en683       eyenix       Eyenix NPU compiler (ONNX/TFLite -> bin, INT8)    stub: team has the toolchain
    en675       eyenix       same family, 1.2 TOPS                             stub
"""
import os
import shutil
import subprocess


class Toolchain:
    name = 'base'        # backend name written into manifest
    target = 'pc'
    model_file = 'model.bin'

    def __init__(self, calib_dir=None, **kw):
        self.calib_dir = calib_dir
        self.opts = kw

    def compile_onnx(self, onnx_path, cfg, out_dir, quantize=False):
        """Return (model_path, info dict). Must write the model into out_dir."""
        raise NotImplementedError


class ToolchainOnnx(Toolchain):
    name = 'onnx'; target = 'pc'; model_file = 'model.onnx'

    def compile_onnx(self, onnx_path, cfg, out_dir, quantize=False):
        import glob
        import onnx
        model = onnx.load(onnx_path)
        onnx.checker.check_model(model)
        opset = max((o.version for o in model.opset_import if o.domain in ('', 'ai.onnx')), default=0)
        out = os.path.join(out_dir, self.model_file)
        info = {'toolchain': 'onnxruntime', 'quantized': False, 'warnings': []}
        imgs = sorted(glob.glob(os.path.join(self.calib_dir, '*.jpg')))[:200] if self.calib_dir else []
        if quantize and not imgs:
            info['warnings'].append('no calibration images, so the package is FP32 instead of INT8')
        if quantize and imgs:
            from onnxruntime.quantization import quantize_static, CalibrationDataReader, QuantType, QuantFormat
            from .postproc import Pre
            import cv2, onnxruntime as ort
            pre = Pre(cfg)
            name = ort.InferenceSession(onnx_path, providers=['CPUExecutionProvider']).get_inputs()[0].name

            class Reader(CalibrationDataReader):
                def __init__(self):
                    self.it = iter(imgs)

                def get_next(self):
                    f = next(self.it, None)
                    return None if f is None else {name: pre(cv2.imread(f))[0]}
            # Quantise Conv/MatMul only. YOLO's final Concat mixes pixel coordinates (0..640) and class
            # probabilities (0..1) in one tensor; quantising that tensor to 8 bits zeroes every score.
            # Per-channel DequantizeLinear needs the `axis` attribute, which only exists from opset 13.
            per_channel = opset >= 13
            if not per_channel:
                info['warnings'].append(f'opset {opset}: per-channel quantisation is not possible, per-tensor was used (slightly less accurate). Export with opset=13')
            import logging; logging.getLogger().setLevel(logging.ERROR)   # onnxruntime's generic pre-processing advice is noise here
            quantize_static(onnx_path, out, Reader(), quant_format=QuantFormat.QDQ,
                            activation_type=QuantType.QUInt8, weight_type=QuantType.QInt8, per_channel=per_channel,
                            op_types_to_quantize=['Conv', 'MatMul'])
            try:   # the package must load on the device runtime; never ship a blob we cannot open ourselves
                ort.InferenceSession(out, providers=['CPUExecutionProvider'])
                info.update(quantized=True, calibration_images=len(imgs))
                if len(imgs) < 50:
                    info['warnings'].append(f'{len(imgs)} calibration images: 50 or more site photos are recommended')
            except Exception as e:  # noqa
                shutil.copy(onnx_path, out)
                info['warnings'].append('the INT8 result could not be loaded, so the package is FP32: ' + str(e)[:160])
        else:
            shutil.copy(onnx_path, out)
        return out, info

class ToolchainCommand(Toolchain):
    """Generic: run a vendor CLI. cmd template gets {onnx} {out} {w} {h} {calib}."""
    cmd = None

    def compile_onnx(self, onnx_path, cfg, out_dir, quantize=True):
        if not self.cmd:
            raise NotImplementedError(f'{self.target}: vendor toolchain command not configured (set WSDK_TC_{self.target.upper()})')
        out = os.path.join(out_dir, self.model_file)
        c = self.cmd.format(onnx=onnx_path, out=out, w=cfg['WIDTH'], h=cfg['HEIGHT'], calib=self.calib_dir or '')
        r = subprocess.run(c, shell=True, capture_output=True, text=True)
        log = os.path.join(out_dir, 'toolchain.log')          # kept with the job record and in support bundles
        open(log, 'w').write(f'$ {c}\n--- stdout\n{r.stdout}\n--- stderr\n{r.stderr}\n--- exit {r.returncode}\n')
        if r.returncode or not os.path.exists(out):
            raise RuntimeError(f'{self.target} toolchain failed (exit {r.returncode}): {(r.stderr or r.stdout)[-800:]}')
        return out, {'toolchain': self.target, 'quantized': True, 'cmd': c, 'log': log}


class ToolchainNovatek(ToolchainCommand):
    name = 'vendor_ai'; target = 'nt98566'
    cmd = os.environ.get('WSDK_TC_NT98566')     # e.g. "nvt_ai_tool --onnx {onnx} --out {out} --calib {calib}"


class ToolchainNovatekAI3(ToolchainCommand):
    name = 'vendor_ai3'; target = 'nt9869x'
    cmd = os.environ.get('WSDK_TC_NT9869X')


class ToolchainEyenix(ToolchainCommand):
    name = 'eyenix'; target = 'en683'
    cmd = os.environ.get('WSDK_TC_EN683')       # Eyenix NPU compiler: ONNX/TFLite in, INT8 PTQ, .bin out


class ToolchainEyenix675(ToolchainEyenix):
    target = 'en675'
    cmd = os.environ.get('WSDK_TC_EN675')


REGISTRY = {t.target: t for t in (ToolchainOnnx, ToolchainNovatek, ToolchainNovatekAI3, ToolchainEyenix, ToolchainEyenix675)}

# One table drives every chooser (terminal, Imager), like SDK Manager's hwdata JSON drives its menus.
TARGET_INFO = {
    'pc':      {'label': 'PC simulator (onnx)',       'note': 'Try it on this PC without a camera. Speed is for reference only'},
    'nt98566': {'label': 'Wisecon camera NT98566',   'note': 'Novatek NPU, INT8. Toolchain: WSDK_TC_NT98566'},
    'nt9869x': {'label': 'Wisecon camera NT9869x',   'note': 'Novatek AI3. Toolchain: WSDK_TC_NT9869X'},
    'en683':   {'label': 'EN683',                   'note': 'Eyenix NPU. Toolchain: WSDK_TC_EN683'},
    'en675':   {'label': 'EN675',                   'note': 'Eyenix. Toolchain: WSDK_TC_EN675'},
}


def targets():
    """[{target, label, note, ready}] for menus. ready = toolchain usable on this machine."""
    return [{'target': t, **TARGET_INFO.get(t, {'label': t, 'note': ''}), 'ready': t == 'pc' or bool(getattr(cls, 'cmd', None))}
            for t, cls in REGISTRY.items()]


def get(target, **kw):
    if target not in REGISTRY:
        raise ValueError(f'unknown target {target}; known: {sorted(REGISTRY)}')
    return REGISTRY[target](**kw)
