# Troubleshooting

Find the message you got. Every failure in the tool has the same shape: a title, `이유` (why), `조치` (what to do) and `기록` (the job record to send if you need help).

```
┌ 실패: <title> ───────────────────
│ 이유  <why>
│ 조치  <what to do>
│ 기록  ~/.wisecon/jobs/<id>.json
└──────────────────────────────────
```

## Before the build starts

### `wisecon: command not found`

The command was installed to `~/.local/bin`, which is not on your `PATH`.

```bash
export PATH="$HOME/.local/bin:$PATH"      # add to ~/.bashrc to keep it
```

### `wisecon` does something unrelated, or prints nothing

Another command, alias or shell function named `wisecon` exists on your machine. Check with `type wisecon`. Run the real one with `command wisecon make`, or rename the other.

### `파일이 없음 / file not found`

```
│ 이유  모델 파일 (--onnx): nope.onnx
│ 조치  경로를 확인하세요. 지금 폴더는 ~/work
```

The path is wrong relative to the folder you are in, which the message prints. `cd` to the model's folder or give the full path. The same message appears for `--labels` and `--cfg`, and `폴더가 없음 / folder not found` for `--calib` and `--eval`.

### `--onnx, --name, --index are required`

You ran `wisecon make` where it cannot ask questions (a script, a pipe, CI). Pass the three flags.

## Before stage 1, a `.pt` file

### `.pt를 변환할 도구가 없음 / Ultralytics not found`

A `.pt` file is exported with Ultralytics, and the tool found no Python on this PC that has it. Run `wisecon make` in the terminal where you train (same virtual environment or conda environment), or `pip install ultralytics`, or name the Python: `WSDK_PT_PYTHON=/path/to/python wisecon make ...`

### `.pt를 열지 못함 / cannot load .pt`

The file is not an Ultralytics model, or it is damaged. The `이유` line carries the loader's message. For a model from another framework, export it to ONNX yourself and give that.

### `검출 모델이 아님 / not a detection model`

The `.pt` is a segmentation, pose or classification model. This version takes detection models only.

### `클래스 이름이 없음 / no class names`

The model has no class names inside and no `labels.txt` was given. Write one: [Class names](prepare-model.md#class-names).

### `주의 labels.txt(…)가 모델에 들어 있는 이름(…)과 다릅니다`

Your `labels.txt` and the names stored in the model disagree. If you did not mean to rename the classes, leave `--labels` out.

## Stage 1, the model is refused

### `ONNX 파일을 읽지 못함 / cannot parse ONNX`

The file is not a valid ONNX model. Usual causes: it is some other file renamed to `.onnx`, the download was cut short, or it is a Git LFS pointer of a few hundred bytes. Check the size with `ls -la`, then export again. See [Preparing Your Model](prepare-model.md).

### `입력 크기가 동적 / dynamic input size`

```
│ 이유  shape ['batch', 3, 'height', 'width']
│ 조치  export 시 imgsz=(384,640)로 고정하세요 (dynamic=False)
```

The model was exported to accept any size. The camera needs one fixed size. Export again without `dynamic=True` and with an explicit `imgsz`.

### `cfg와 입력 크기 불일치 / cfg size != model input`

```
│ 이유  model 640x640, cfg 640x384
│ 조치  --cfg를 빼면 모델 크기에 맞춰집니다. 또는 cfg의 WIDTH=640 HEIGHT=640로 맞추거나 모델을 다시 내보내세요
```

You gave a settings file with `--cfg`, and its size disagrees with the model. Leave `--cfg` out and the settings follow the model, or correct `WIDTH` and `HEIGHT` in your file. See [Input size](prepare-model.md#input-size).

### `주의 입력 640×640은 16:9 영상보다 세로가 길어 …`

Not an error. The model is taller than camera video, so part of every frame is padding. It works; re-export at the size the message suggests to make it faster.

### `라벨 수와 모델 클래스 수가 다름 / labels != model classes`

```
│ 이유  labels.txt 80줄, 모델 출력은 2클래스
│ 조치  학습에 쓴 data.yaml의 names 순서대로 labels.txt를 다시 만드세요 (한 줄에 하나)
```

`labels.txt` has a different number of lines than the model has classes. Most often it is the wrong file, for example the 80-class COCO list with a 2-class model. Blank lines are ignored, so a trailing empty line is not the cause.

### `labels.txt가 비어 있음 / labels empty`

The file has no names in it. One class per line.

### `모델 이름 규칙 위반 / bad name`

```
│ 이유  "안전모": 영문·숫자만, 32자 이내 (파일 이름과 장치 슬롯에 쓰임)
```

Names are letters and digits only: `HardHat`, `Vest2`. No spaces, dashes, underscores or Korean.

### `index/version 범위 밖 / out of range`

The slot must be 0 to 999 and the version 1 or more.

## Stages 2 and 3, the result is not what you wanted

### `판정 WARN · FP32로 냈습니다: 보정 이미지가 없어 …`

You asked for INT8 but gave no site photos, so the package is full precision. Add `--calib DIR`. See [Site Photos and Accuracy](calibration.md).

### `주의 보정 이미지 N장: 50장 이상 현장 사진 권장`

The build worked with few photos. Accuracy on site may differ. Add photos when you can.

### `주의 opset 12: 채널별 양자화 불가 …`

The model was exported with an opset older than 13, which forces a coarser conversion. Export again with `opset=13` for better accuracy.

### `판정 FAIL`

The converted model disagrees with the original too much. The tool does not install it. Follow [If the verdict is WARN or FAIL](calibration.md#if-the-verdict-is-warn-or-fail).

### `기준 모델이 판정 이미지에서 아무것도 찾지 못했습니다`

The **original** model found no objects in any verification image, so there is nothing to compare. Either the images do not contain your objects, or the settings file does not match how the model was trained. Try images you know contain the objects.

### `판정 없음 · 판정 이미지가 없었습니다`

No images were available for the comparison. Give `--calib` or `--eval`.

## Sending to the camera

### No camera is found

`카메라 찾기 … 없음`, or `wisecon cameras` prints `같은 네트워크에서 카메라를 찾지 못했습니다`.

Discovery is a broadcast on UDP port 18080, so it only reaches cameras on the same network segment.

| Check | How |
|---|---|
| Is the camera on and reachable? | Open its address in a browser |
| Same subnet? | A camera at `192.168.1.x` is not found from `192.168.2.x` or through a VPN |
| Firewall on your PC? | Allow UDP 18080, for example `sudo ufw allow 18080/udp` |
| Guest Wi-Fi? | Many block devices from seeing each other |

Discovery is a convenience. You can always give the address: `--install http://192.168.1.20:8080`.

### `카메라에 연결할 수 없음: http://… (No route to host)`

The address does not answer. The package itself was built and is in the `--out` folder; fix the address and send it again, or upload it through the camera's web page. `Connection refused` instead means the machine is there but nothing is listening on that port: check the port number.

### `package is not signed`

The camera requires a signed package and yours is test-only. See [Licence and Signing](licence.md).

### `file name must be NNN_Name_V_WxH.wpk`

The file was renamed. Use the name the tool gave it.

### `모델을 열 수 없음 …`

The camera opened the model as a test and it failed, so the install was refused and the previous model in that slot was put back. The usual cause is a package built for a different target than this camera. Build again with this camera selected.

### `20초 안에 프레임이 처리되지 않음`

The model is installed and started but no video is reaching it. This is about the camera's video input, not the model.

### The live view shows no boxes

In order of likelihood: nothing the model knows is in view; the names look wrong because `labels.txt` is in the wrong order; the model's own accuracy on this scene is poor. The verdict cannot tell you the last one, see the warning in [Reading the Result](result.md#the-verdict).

### The model I had in that slot is gone

A package with the same slot number replaced it. Roll back: [Going back](deploy.md#going-back).

## Asking for help

Send the job record named on the `기록` line, or a support bundle:

```bash
wisecon make ... --export-logs ./support
```

Neither contains your model.
