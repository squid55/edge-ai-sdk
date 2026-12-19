# Troubleshooting

Find the message you got. Every failure in the tool has the same shape: a title, `Why`, `Fix`, and `Record` (the job record to send if you need help).

```
┌─ Failed: <title> ─────────────────┐
│ Why     <what went wrong>         │
│ Fix     <what to do>              │
│ Record  ~/.wisecon/jobs/<id>.json │
└───────────────────────────────────┘
```

## Before the build starts

### `wisecon: command not found`

The command was installed to `~/.local/bin`, which is not on your `PATH`.

```bash
export PATH="$HOME/.local/bin:$PATH"      # add to ~/.bashrc to keep it
```

### `wisecon` does something unrelated, or prints nothing

Another command, alias or shell function named `wisecon` exists on your machine. Check with `type wisecon`. Run the real one with `command wisecon make`, or rename the other.

### `Failed: file not found`

```
┌─ Failed: file not found ─────────────────────────────┐
│ Why     model file (--onnx): nope.onnx               │
│ Fix     Check the path. The current folder is ~/work │
└──────────────────────────────────────────────────────┘
```

The path is wrong relative to the folder you are in, which the message prints. `cd` to the model's folder or give the full path. The same message appears for `--labels` and `--cfg`, and `Failed: folder not found` for `--calib` and `--eval`.

### `--onnx, --name, --index are required`

You ran `wisecon make` where it cannot ask questions (a script, a pipe, CI). Pass the three flags.

## Before stage 1, a `.pt` file

### `Failed: Ultralytics not found`

A `.pt` file is exported with Ultralytics, and the tool found no Python on this PC that has it. Run `wisecon make` in the terminal where you train (same virtual environment or conda environment), or `pip install ultralytics`, or name the Python: `WSDK_PT_PYTHON=/path/to/python wisecon make ...`

### `Failed: cannot load .pt`

The file is not an Ultralytics model, or it is damaged. The `Why` line carries the loader's message. For a model from another framework, export it to ONNX yourself and give that.

### `Failed: not a detection model`

The `.pt` is a segmentation, pose or classification model. This version takes detection models only.

### `Failed: no class names`

The model has no class names inside and no `labels.txt` was given. Write one: [Class names](prepare-model.md#class-names).

### `Note  labels.txt (...) differs from the names stored in the model (...)`

Your `labels.txt` and the names stored in the model disagree. If you did not mean to rename the classes, leave `--labels` out.

## Stage 1, the model is refused

### `Failed: cannot parse ONNX`

The file is not a valid ONNX model. Usual causes: it is some other file renamed to `.onnx`, the download was cut short, or it is a Git LFS pointer of a few hundred bytes. Check the size with `ls -la`, then export again. See [Preparing Your Model](prepare-model.md).

### `Failed: dynamic input size`

```
┌─ Failed: dynamic input size ─────────────────────────────────────┐
│ Why     shape ['batch', 3, 'height', 'width']                    │
│ Fix     Export with a fixed size: imgsz=(384,640), dynamic=False │
│ Record  ~/.wisecon/jobs/<id>.json                                │
└──────────────────────────────────────────────────────────────────┘
```

The model was exported to accept any size. The camera needs one fixed size. Export again without `dynamic=True` and with an explicit `imgsz`.

### `Failed: settings size differs from the model input`

```
┌─ Failed: settings size differs from the model input ──────────────────────────────────────┐
│ Why     model 640x640, settings file 640x384                                              │
│ Fix     Leave --cfg out and the settings follow the model. Or set WIDTH=640 HEIGHT=640 in │
│         your file, or export the model again                                              │
│ Record  ~/.wisecon/jobs/<id>.json                                                         │
└───────────────────────────────────────────────────────────────────────────────────────────┘
```

You gave a settings file with `--cfg`, and its size disagrees with the model. Leave `--cfg` out and the settings follow the model, or correct `WIDTH` and `HEIGHT` in your file. See [Input size](prepare-model.md#input-size).

### `Note  input 640x640 is taller than 16:9 video ...`

Not an error. The model is taller than camera video, so part of every frame is padding. It works; re-export at the size the message suggests to make it faster.

### `Failed: class names do not match the model`

```
┌─ Failed: class names do not match the model ─────────────────────────────────────────────────┐
│ Why     labels.txt has 80 lines, the model has 2 classes                                     │
│ Fix     Write labels.txt again in the order of names in the data.yaml used for training, one │
│         per line. Or leave --labels out if the model carries its names                       │
│ Record  ~/.wisecon/jobs/<id>.json                                                            │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
```

`labels.txt` has a different number of lines than the model has classes. Most often it is the wrong file, for example the 80-class COCO list with a 2-class model. Blank lines are ignored, so a trailing empty line is not the cause.

### `Failed: labels.txt is empty`

The file has no names in it. One class per line.

### `Failed: bad name`

```
┌─ Failed: bad name ───────────────────────────────────────────────────────────────────────┐
│ Why     "hard-hat": letters and digits only, up to 32 (it becomes part of the file name) │
│ Fix     Use a name like HardHat or Vest2                                                 │
│ Record  ~/.wisecon/jobs/<id>.json                                                        │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

Names are letters and digits only: `HardHat`, `Vest2`. No spaces, dashes or underscores.

### `Failed: slot or version out of range`

The slot must be 0 to 999 and the version 1 or more.

## Stages 2 and 3, the result is not what you wanted

### `Verdict WARN: built as FP32: no calibration images ...`

You asked for INT8 but gave no site photos, so the package is full precision. Add `--calib DIR`. See [Site Photos and Accuracy](calibration.md).

### `Note  N calibration images: 50 or more site photos are recommended`

The build worked with few photos. Accuracy on site may differ. Add photos when you can.

### `Note  opset 12: per-channel quantisation is not possible ...`

The model was exported with an opset older than 13, which forces a coarser conversion. Export again with `opset=13` for better accuracy.

### `Verdict FAIL`

The converted model disagrees with the original too much. The tool does not install it. Follow [If the verdict is WARN or FAIL](calibration.md#if-the-verdict-is-warn-or-fail).

### `the original model found nothing in the verification images`

The **original** model found no objects in any verification image, so there is nothing to compare. Either the images do not contain your objects, or the settings file does not match how the model was trained. Try images you know contain the objects.

### `No verdict: there were no images to verify on`

No images were available for the comparison. Give `--calib` or `--eval`.

## Sending to the camera

### No camera is found

`Find cameras ... none`, or `wisecon cameras` prints `No camera answered in this network`.

Discovery is a broadcast on UDP port 18080, so it only reaches cameras on the same network segment.

| Check | How |
|---|---|
| Is the camera on and reachable? | Open its address in a browser |
| Same subnet? | A camera at `192.168.1.x` is not found from `192.168.2.x` or through a VPN |
| Firewall on your PC? | Allow UDP 18080, for example `sudo ufw allow 18080/udp` |
| Guest Wi-Fi? | Many block devices from seeing each other |

Discovery is a convenience. You can always give the address: `--install http://192.168.1.20:8080`.

### `Cannot reach the camera: http://... (No route to host)`

The address does not answer. The package itself was built and is in the `--out` folder; fix the address and send it again, or upload it through the camera's web page. `Connection refused` instead means the machine is there but nothing is listening on that port: check the port number.

### `package is not signed`

The camera requires a signed package and yours is test-only. See [Licence and Signing](licence.md).

### `file name must be NNN_Name_V_WxH.wpk`

The file was renamed. Use the name the tool gave it.

### `install refused: ...`

The camera opened the model as a test and it failed, so the install was refused and the previous model in that slot was put back. The usual cause is a package built for a different target than this camera. Build again with this camera selected.

### `no frame processed in 20 s`

The model is installed and started but no video is reaching it. This is about the camera's video input, not the model.

### The live view shows no boxes

In order of likelihood: nothing the model knows is in view; the names look wrong because `labels.txt` is in the wrong order; the model's own accuracy on this scene is poor. The verdict cannot tell you the last one, see the warning in [Reading the Result](result.md#the-verdict).

### The model I had in that slot is gone

A package with the same slot number replaced it. Roll back: [Going back](deploy.md#going-back).

## Asking for help

Send the job record named on the `Record` line, or a support bundle:

```bash
wisecon make ... --export-logs ./support
```

Neither contains your model.
