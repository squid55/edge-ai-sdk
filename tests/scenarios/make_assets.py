"""Build the model variants the scenario run needs (needs ultralytics + network once). ~2 min on CPU.
    python tests/scenarios/make_assets.py [out_dir]   (default ~/novatek-npu/scenario-assets)
"""
import os, shutil, sys
from ultralytics import YOLO
out = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser('~/novatek-npu/scenario-assets'))
os.makedirs(out, exist_ok=True); os.chdir(out)
def exp(model, dst, **kw):
    p = YOLO(model).export(format='onnx', **kw); shutil.copy(p, dst)
# a user-trained model: 1 epoch on coco8, exported with opset 12 (what an older recipe gives)
YOLO('yolov8n.pt').train(data='coco8.yaml', epochs=1, imgsz=640, device='cpu', project='runs', name='t', exist_ok=True, verbose=False, plots=False)
exp('runs/t/weights/best.pt', 'mymodel.onnx', imgsz=[384, 640], opset=12)
# a 1-class model (person only)
YOLO('yolov8n.pt').train(data='coco8.yaml', epochs=1, imgsz=640, device='cpu', project='runs', name='one', exist_ok=True, verbose=False, plots=False, single_cls=True)
exp('runs/one/weights/best.pt', 'oneclass.onnx', imgsz=[384, 640], opset=13)
open('one_label.txt', 'w').write('person\n')
exp('yolov8n.pt', 'square640.onnx', imgsz=640, opset=13)
exp('yolov8n.pt', 'dynamic.onnx', imgsz=[384, 640], opset=13, dynamic=True)
exp('yolo11n.pt', 'yolo11.onnx', imgsz=[384, 640], opset=13)
exp('yolov5nu.pt', 'yolov5u.onnx', imgsz=[384, 640], opset=13)
open('bad.onnx', 'w').write('garbage\n')
print('assets in', out, sorted(f for f in os.listdir(out) if f.endswith(('.onnx', '.txt'))))
