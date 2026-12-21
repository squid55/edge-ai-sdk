"""Inference backends. One class per runtime; the daemon only sees Backend.

    OnnxBackend      PC: onnxruntime, CPU. Used by the prototype.
    VendorAiBackend  Novatek vendor_ai (NT9856x/NT9869x). Not runnable on a PC;
                     the method bodies document the exact call order from the
                     Novatek model-zoo sample (samples/util/util_model.c) so the
                     C daemon on the camera follows the same shape.
"""
import numpy as np


class Backend:
    name = 'base'

    def __init__(self, model_path, cfg):
        self.model_path = model_path
        self.cfg = cfg

    def infer(self, x):
        """x: float32 NCHW (1,3,H,W) already pre-processed. Returns list of np.ndarray.
        model_path is a file path, or the model as bytes when the package keeps it encrypted."""
        raise NotImplementedError

    def close(self):
        pass


class OnnxBackend(Backend):
    name = 'onnx'

    def __init__(self, model_path, cfg, threads=2):
        super().__init__(model_path, cfg)
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.intra_op_num_threads = threads
        so.log_severity_level = 3
        self.sess = ort.InferenceSession(model_path, so, providers=['CPUExecutionProvider'])
        self.inp = self.sess.get_inputs()[0]
        shape = self.inp.shape
        if len(shape) == 4 and all(isinstance(v, int) for v in shape[2:]):
            if (shape[2], shape[3]) != (int(cfg['HEIGHT']), int(cfg['WIDTH'])):
                raise ValueError(f'model input {shape[3]}x{shape[2]} != cfg {cfg["WIDTH"]}x{cfg["HEIGHT"]}')
        self.outputs = [o.name for o in self.sess.get_outputs()]

    def infer(self, x):
        return self.sess.run(None, {self.inp.name: x.astype(np.float32)})


class VendorAiBackend(Backend):
    """Novatek vendor_ai. Build order (util_model.c, CNN2.5 'AI2' path):

    once per process
        hd_common_mem_init(&mem_cfg)                    HDAL pool for model + work buffers
        vendor_ai_cfg_set(VENDOR_AI_CFG_PLUGIN_ENGINE, vendor_ai_cpu1_get_engine())
        vendor_ai_init()
    per model (proc_id = model slot, several may be open at once)
        alloc_mem_load_bin(&proc_mem, "model", "nvt_model.bin")
        vendor_ai_net_set(proc_id, VENDOR_AI_NET_PARAM_CFG_MODEL, &proc_mem)
        vendor_ai_net_set(proc_id, VENDOR_AI_NET_PARAM_CFG_BUF_OPT, SHRINK)   optional, smaller work buffer
        vendor_ai_net_open(proc_id)
        vendor_ai_net_get(proc_id, VENDOR_AI_NET_PARAM_CFG_WORKBUF, &wbuf)    size -> allocate -> set back
        vendor_ai_net_start(proc_id)
        vendor_ai_net_get(proc_id, VENDOR_AI_NET_PARAM_INFO / IN_PATH_LIST / OUT_PATH_LIST)
        vendor_ai_net_get(proc_id, in_path[i], &in_buf[i])                   input tensor descriptors
    per frame
        write planar input into in_buf (uint8 image mode or int8), flush cache
        vendor_ai_net_proc(proc_id)                                          blocks; ~15 ms yolov8n 640x384 on NT98566
        read out_buf[i] (int8/int16 + scale) -> float
    teardown
        vendor_ai_net_stop(proc_id); vendor_ai_net_close(proc_id)
        vendor_ai_uninit(); hd_common_mem_uninit()

    On CNN3.0 chips the same calls are vendor_ai3_*; on NPU1 chips vendor_npu_*.
    Model switching = close one proc_id, open another: no reboot, no daemon restart.
    """
    name = 'vendor_ai'

    def __init__(self, model_path, cfg):
        raise NotImplementedError('vendor_ai runs on the camera; use the C daemon (wsdk/camera/) there')


BACKENDS = {'onnx': OnnxBackend, 'vendor_ai': VendorAiBackend}


def open_backend(kind, model_path, cfg):
    if kind not in BACKENDS:
        raise ValueError(f'unknown backend {kind}')
    return BACKENDS[kind](model_path, cfg)
