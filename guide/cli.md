# Command Reference

![The wisecon start screen](img/wisecon-cli.png)

Typed alone on a terminal, `wisecon` opens this start screen. In a script it prints the help.

```
wisecon make | imager | cameras | daemon | serve | pack | docs
wisecon --version
```

## wisecon make

Build a package. With no arguments it asks; see [Terminal, wisecon make](make.md).

| Option | Meaning | Default |
|---|---|---|
| `--onnx FILE`, `--model FILE` | The model: `.onnx`, or an Ultralytics `.pt` | asked |
| `--labels FILE` | Class names, one per line | the names stored in the model |
| `--name NAME` | Letters and digits, up to 32 | asked |
| `--index N` | Slot on the camera, 0 to 999 | asked |
| `--version N` | Version number in the file name | 1 |
| `--cfg FILE` | Your own model settings (thresholds, input size) | built-in, fitted to the model's input size |
| `--target T` | `pc`, `nt98566`, `nt9869x`, `en683`, `en675` | `pc`, or the chosen camera's |
| `--calib DIR` | Site photos for INT8 | none, which gives FP32 |
| `--eval DIR` | Photos for the verdict | 20 of the `--calib` photos |
| `--no-quantize` | Build FP32 | |
| `--no-eval` | Skip the verdict | |
| `--split-head` | Give the model two outputs, boxes and scores, instead of one joined output. Camera targets always do this; on `pc` it lets you try that form on the simulator | off |
| `--license FILE` | Licence used to sign | `~/.wisecon/license.txt` |
| `--out DIR` | Where the `.wpk` is written | `./out` |
| `--install URL` or `auto` | Send to a camera, start, confirm frames | |
| `--sd DIR` | Copy to a memory card folder | |
| `--response-file FILE` | Read options from an `.ini` | |
| `--export-response-file FILE` | Write this run's options as `.ini` | |
| `--export-logs DIR` | Write a support bundle zip | |
| `--print-command` | Print the equivalent command and stop | |
| `--list-cameras` | List cameras and stop | |
| `-i` | Ask the questions even when flags are given | |
| `--server URL`, `--key KEY` | Use a hosted build service instead of this PC | |

## wisecon imager

| Option | Meaning | Default |
|---|---|---|
| `--port N` | Port of the local page | 8095 |
| `--out DIR` | Where packages are written | `~/WiseconEdgeAI` |
| `--calib DIR`, `--eval DIR` | Photo folders | none |
| `--license FILE` | Licence | `~/.wisecon/license.txt` |
| `--no-browser` | Do not open a browser | |

## wisecon cameras

Lists cameras on this network: address, host, version, target, models installed, models running. Exit code 1 when none answer.

## wisecon daemon

The camera software on a PC. See [Working Without a Camera](simulator.md).

| Option | Meaning | Default |
|---|---|---|
| `--source S` | Image folder, video file or `rtsp://` | required |
| `--port N` | | 8080 |
| `--fps N` | Frame rate when looping images | 10 |
| `--autostart` | Start the models that were running before | off |
| `--license-key KEY` | Accept only packages signed with this key | accept all |
| `--sd DIR` | Watch a folder as a memory card | |
| `--install-dir DIR` | Where installed models are kept | `~/.wisecon/installed` |
| `--no-discovery` | Do not answer discovery | |

## wisecon verify

Compares what a camera detected with what your original model detects on this PC, on the same images, and gives PASS, WARN or FAIL by the same rule as the package verdict. Use it for a model built for a camera processor, which cannot be judged on the PC.

```bash
wisecon verify --onnx best.pt --images photos/ --results from_camera/
```

| Option | Meaning | Default |
|---|---|---|
| `--onnx FILE`, `--model FILE` | The original model, `.onnx` or `.pt` | required |
| `--images DIR` | The images that were run on the camera | required |
| `--results DIR` | One result file per image, named like the image: `door.jpg` and `door.json` or `door.txt` | required |
| `--labels FILE`, `--cfg FILE` | As in `wisecon make` | from the model |
| `--json` | Print the full report as JSON | |

A result file is either JSON, `{"detections": [{"box": [x1, y1, x2, y2], "score": 0.88, "class": 0}]}` with boxes in pixels of the image, or the text table that the camera vendor's sample program prints. The exit code is 1 on FAIL.

```
┌─ The camera agrees with this PC ─────────────────────────────────────────┐
│ Verdict PASS: box match 100%, IoU 1.00                                   │
│ 2 images, 17 objects on this PC, 17 found by the camera in the same      │
│ place, 0 missed, 0 extra                                                 │
│ Scores on the camera are +0.00 against this PC on average                │
└──────────────────────────────────────────────────────────────────────────┘
```

## wisecon serve, wisecon pack

`serve` runs a shared build service for a team; `pack` wraps files you already converted yourself. Both are for integrators. See the repository's `docs/API.md`.

## wisecon docs

Opens this guide in a browser and prints its address.

## Environment variables

| Variable | Same as |
|---|---|
| `WSDK_LICENSE` | `--license` |
| `WSDK_CALIB`, `WSDK_EVAL` | `--calib`, `--eval` |
| `WSDK_SERVER`, `WSDK_API_KEY` | `--server`, `--key` |
| `WSDK_PT_PYTHON` | The Python used to export a `.pt` (one that has Ultralytics) |
| `WSDK_JOBS_DIR` | Where job records go, default `~/.wisecon/jobs` |
| `NO_COLOR` | Turn off colours |
