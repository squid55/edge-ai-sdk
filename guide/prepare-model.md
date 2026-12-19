# Preparing Your Model

The SDK takes the model you have: an Ultralytics `.pt` file as it came out of training, or an ONNX file. This page says what happens to each and what to check.

## What the SDK accepts

| Requirement | Why |
|---|---|
| ONNX, opset 11 or newer (13 recommended) | Older opsets lack operators the camera converter needs. Opset 13 gives better INT8 accuracy. |
| One image input, shape `1 × 3 × height × width` | The camera feeds one frame at a time. |
| Fixed input size | The camera allocates memory once. A model that accepts any size cannot be converted. |
| Input size equal to the settings file | Default is 640 wide, 384 high. See [another size](#using-another-input-size). |
| Raw detection output, no built-in NMS | The camera does the last step itself. This is the Ultralytics default. |

Tested: YOLOv8 detection models. YOLO11 and YOLOv5u have the same output layout and pass the checks.

## From a `.pt` file (Ultralytics)

Give the `.pt` file to the tool. Nothing else is needed.

```bash
wisecon make --model best.pt --name HardHat --index 20 --calib ./site-photos
```

```
  .pt → ONNX       ✓  5.5s  Ultralytics 8.4.245로 내보냄
  클래스 이름    모델에서 읽음: Hardhat, NO-Hardhat
```

The tool exports the model to ONNX at the right size on your PC, reads the class names out of it, and carries on with the usual four stages. Your `.pt` file is not changed and nothing is written next to it.

The export uses Ultralytics, which the tool looks for on your PC. Run `wisecon make` in the same terminal where you train, with the same virtual environment or conda environment active, and it is found. If it is not:

```
┌ 실패: .pt를 변환할 도구가 없음 / Ultralytics not found ──────────────────────────────────────────
│ 이유  Ultralytics가 설치된 파이썬을 이 PC에서 찾지 못했습니다
│ 조치  모델을 학습한 환경(venv·conda)을 켠 터미널에서 다시 실행하거나 pip install ultralytics. …
└──────────────────────────────────────────────────────────────────────────────────────────────────
```

To point at a specific Python: `WSDK_PT_PYTHON=/path/to/venv/bin/python wisecon make ...`

### Exporting by hand

You can still export yourself and give the `.onnx`:

```bash
yolo export model=best.pt format=onnx imgsz=384,640 opset=13
```

!!! warning "`imgsz` is height first"
    `imgsz=384,640` means 384 high, 640 wide. Writing `640,384` gives a tall model and the SDK stops with `cfg와 입력 크기 불일치 / cfg size != model input`.

!!! warning "Do not add `dynamic=True` or `nms=True`"
    `dynamic=True` makes the size variable, and the SDK stops with `입력 크기가 동적 / dynamic input size`. `nms=True` bakes the last step into the model and changes the output layout.

!!! danger "A `.pt` file from someone else is a program"
    A `.pt` file can run code when it is opened, by this tool or by any other. Only use `.pt` files you trained yourself or trust. For a file from elsewhere, do the export inside a container with no network and give the tool the `.onnx`.

## From a dataset only

Train first. This is outside the SDK; a minimal example:

```bash
yolo detect train data=my-data.yaml model=yolov8n.pt imgsz=640 epochs=50
yolo export model=runs/detect/train/weights/best.pt format=onnx imgsz=384,640 opset=13
```

Keep some of the images. You will use them as [site photos](calibration.md).

## Class names

A `.pt` file and an ONNX file exported by Ultralytics both carry the class names inside. The tool reads them, so you do not need `labels.txt`.

You need `labels.txt` only when the model has no names in it (an ONNX file from another exporter), or when you want other names on screen than the ones used in training. Then: one class name per line, in training order. With Ultralytics the order is the `names:` list in your `data.yaml`.

```yaml
# data.yaml
names:
  0: Hardhat
  1: NO-Hardhat
```

```
Hardhat
NO-Hardhat
```

The SDK counts the lines and compares with the model. If the model carries names and your file disagrees with them, it warns:

```
  주의  labels.txt(NO-Hardhat, Hardhat…)가 모델에 들어 있는 이름(Hardhat, NO-Hardhat…)과 다릅니다. 순서를 확인하세요
```

For a model without names it cannot check the order, so a swapped file builds fine and then shows "Hardhat" on bare heads. If the names on the live view look swapped, this file is the cause.

## Using another input size

The default settings file is for 640 × 384. For another size, copy it and change two lines:

```bash
cp wsdk/defaults/yolov8n_coco.cfg my.cfg     # then edit WIDTH= and HEIGHT=
wisecon make --cfg my.cfg ...
```

Wide sizes such as 640 × 384 suit camera video, which is 16:9. A square 640 × 640 model wastes a third of its work on padding.

## Checklist

- [ ] You have `best.pt`, or a `best.onnx` exported with a fixed `imgsz`
- [ ] The class names the tool prints are the ones you trained with
- [ ] If you give `labels.txt`: as many lines as classes, in training order
- [ ] You have 50 or more photos from the site
