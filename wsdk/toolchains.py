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
        onnx.checker.check_model(onnx.load(onnx_path))
        out = os.path.join(out_dir, self.model_file)
        info = {'toolchain': 'onnxruntime', 'quantized': False}
        imgs = sorted(glob.glob(os.path.join(self.calib_dir, '*.jpg')))[:200] if self.calib_dir else []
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
            quantize_static(onnx_path, out, Reader(), quant_format=QuantFormat.QDQ,
                            activation_type=QuantType.QUInt8, weight_type=QuantType.QInt8, per_channel=True,
                            op_types_to_quantize=['Conv', 'MatMul'])
            info.update(quantized=True, calibration_images=len(imgs))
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
        if r.returncode or not os.path.exists(out):
            raise RuntimeError(f'{self.target} toolchain failed: {r.stderr[-800:]}')
        return out, {'toolchain': self.target, 'quantized': True, 'cmd': c}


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


def get(target, **kw):
    if target not in REGISTRY:
        raise ValueError(f'unknown target {target}; known: {sorted(REGISTRY)}')
    return REGISTRY[target](**kw)
