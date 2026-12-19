# Preparing Your Model

The SDK starts from an ONNX file. Most people have something else at this point: a `.pt` file, or only a dataset. This page gets you from either to the two files the SDK wants.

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

```bash
pip install ultralytics
yolo export model=best.pt format=onnx imgsz=384,640 opset=13
```

This writes `best.onnx` next to `best.pt`.

!!! warning "`imgsz` is height first"
    `imgsz=384,640` means 384 high, 640 wide. Writing `640,384` gives a tall model and the SDK stops with `cfg와 입력 크기 불일치 / cfg size != model input`.

!!! warning "Do not add `dynamic=True` or `nms=True`"
    `dynamic=True` makes the size variable, and the SDK stops with `입력 크기가 동적 / dynamic input size`. `nms=True` bakes the last step into the model and changes the output layout.

!!! danger "A `.pt` file from someone else is a program"
    A `.pt` file can run code when it is opened. Only export models you trained yourself or trust, or do the export inside a container with no network.

## From a dataset only

Train first. This is outside the SDK; a minimal example:

```bash
yolo detect train data=my-data.yaml model=yolov8n.pt imgsz=640 epochs=50
yolo export model=runs/detect/train/weights/best.pt format=onnx imgsz=384,640 opset=13
```

Keep some of the images. You will use them as [site photos](calibration.md).

## Writing labels.txt

One class name per line, in training order. With Ultralytics the order is the `names:` list in your `data.yaml`.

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

The SDK counts the lines and compares with the model. It cannot check the order, so a swapped file builds fine and then shows "Hardhat" on bare heads. If the names on the live view look swapped, this file is the cause.

## Using another input size

The default settings file is for 640 × 384. For another size, copy it and change two lines:

```bash
cp wsdk/defaults/yolov8n_coco.cfg my.cfg     # then edit WIDTH= and HEIGHT=
wisecon make --cfg my.cfg ...
```

Wide sizes such as 640 × 384 suit camera video, which is 16:9. A square 640 × 640 model wastes a third of its work on padding.

## Checklist

- [ ] `best.onnx` exists and was exported with a fixed `imgsz`
- [ ] `labels.txt` has exactly as many lines as the model has classes
- [ ] The lines are in training order
- [ ] You have 50 or more photos from the site
