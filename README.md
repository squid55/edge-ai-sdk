# Wisecon Edge AI SDK

Turn a trained detection model into a package that runs on a Wisecon camera, on your own PC, with one command.

[![CI](https://github.com/squid55/edge-ai-sdk/actions/workflows/ci.yml/badge.svg)](https://github.com/squid55/edge-ai-sdk/actions/workflows/ci.yml)
![version](https://img.shields.io/badge/version-0.5.5-blue)
![python](https://img.shields.io/badge/python-3.9%2B-blue)
![status](https://img.shields.io/badge/status-prototype-orange)

[한국어 README](README.ko.md)

---

## Overview

The Edge AI SDK is the open model path for Wisecon IP cameras. A customer who has trained a model on their own data brings the ONNX file and a class list; the SDK checks it, converts it for the camera (INT8 where possible), verifies the converted model against the original, and writes a single signed package file. The camera installs that file into a slot and starts running it. No reboot, no vendor engineer in the loop.

Design points:

- **The model never leaves your PC.** Compilation runs locally by default. A hosted compile service exists for teams that want it, but it is opt-in.
- **The product is a file.** Every path ends with `NNN_Name_V_WxH.wpk`. How it reaches the camera (LAN, the camera's web page, a memory card) is your choice.
- **Every package carries a verdict.** PASS, WARN or FAIL from comparing the converted model with the FP32 original on real images. Silent precision fallbacks do not happen.
- **Failures explain themselves.** Each error says what went wrong, why, and how to fix it, in one message.
- **Two front ends, one engine.** A terminal tool in the style of NVIDIA SDK Manager `--cli`, and a one-page browser tool in the style of Raspberry Pi Imager. Both call the same pipeline and both can print the exact command line to repeat a run.

## Architecture

<p align="center"><img src="docs/img/architecture.svg" alt="Architecture: inputs on your PC go through check, convert, verify and package stages into a .wpk file, which is delivered to the camera daemon that verifies, installs into a slot, runs it and exposes REST, SSE and MJPEG outputs" width="100%"></p>

| Component | Module | Role |
|---|---|---|
| Package format `.wpk` | `wsdk/pkg.py` | tar.gz with `manifest.json`, model, `model.cfg`, `labels.txt`, optional `postproc.py`. Per-file SHA-256, HMAC-SHA256 signature. See [docs/SPEC-wpk.md](docs/SPEC-wpk.md). |
| Compile pipeline | `wsdk/compile_server.py`, `wsdk/toolchains.py`, `wsdk/eval.py` | Preflight, conversion, verification, packaging. Reports progress to whichever front end is driving it. |
| Terminal tool | `wsdk/compile.py` (`wisecon make`) | Interactive prompts or flags, four-stage progress, result box, delivery, first-frame confirmation. |
| Imager | `wsdk/imager.py` + `wsdk/web/imager.html` (`wisecon imager`) | Local web page: model, camera, make. Step checklist, command line copy, response file, support bundle. |
| Camera daemon | `wsdk/daemon.py` (`wisecon daemon`) | Camera side. PC simulator today; the same REST, SSE and MJPEG API the board daemon will serve. |
| Discovery | `wsdk/discover.py` (`wisecon cameras`) | UDP broadcast on port 18080; cameras answer with URL, target, version and whether they require signed packages. |
| Backends | `wsdk/backends.py`, `wsdk/postproc.py` | onnxruntime today; `VendorAiBackend` documents the Novatek call sequence. YOLO decode and NMS built in, custom post-processing as a plugin. |

## Quick start

### Requirements

- Python 3.9 or newer. Developed and tested on Linux (Ubuntu 22.04); macOS and Windows are expected to work but are not covered by CI. The Linux single-file executable needs no Python at all.
- A detection model exported to ONNX with a static NCHW input and opset 11 or newer. YOLOv8 raw-head export (no NMS) is the tested path.
- 50 to 200 photos from the deployment site for INT8 calibration. Without them the package is built in FP32 and marked WARN.

### Install

```bash
pip install .            # from a checkout; `pip install wisecon-edge` once published
wisecon --version
```

Single executable (Linux, about 300 MB, onnxruntime included):

```bash
make exe                 # -> dist/wisecon, same commands
```

### Build your first package

```bash
wisecon make
```

With no arguments the tool asks four groups of questions (model, camera, options, what to do afterwards), finds cameras on the network, then runs. The session below is shown in English; the tool currently prints these messages in Korean.

```
1/4 Model      model file, class file, name, slot
2/4 Camera     cameras found on the LAN; target follows the camera; licence status
3/4 Options    INT8 [Y/n], calibration folder, verification folder
4/4 After      send to the camera and run | file only | copy to memory card

Summary  yolov8n_384x640.onnx (80 classes) -> Helmet, slot 10 · pc · INT8 (120 calib, 20 verify) -> http://192.168.1.20:8080
[1/4] Check         ✓  0.9s  opset 13, input 640×384, 80 classes, 233 nodes
[2/4] Convert INT8  ✓ 22.6s  64 Conv/MatMul in INT8, 169 in FP32
[3/4] Verify        ✓  2.9s  PASS  box match 94%, IoU 0.96  (20 images, PC 59.8 -> 62.4 ms)
[4/4] Package       ✓  0.1s  signed: demo
┌ Package ready ─────────────────────────────────────
│ ~/out/010_Helmet_1_640x384.wpk  2.6 MB
│ verdict PASS · box match 94%, IoU 0.96
│ INT8 · 62.4 ms on this PC (reference) · signed demo
└────────────────────────────────────────────────────
[1/2] Install       ✓  0.4s  010_Helmet_1_640x384 running
[2/2] First frames  ✓  1.1s  camera is processing: 6 frames, 53 ms inference
Done  28.1s · live http://192.168.1.20:8080/#live · record ~/.wisecon/jobs/01746ce61ab6.json
Repeat with: wisecon make --onnx ~/models/yolov8n_384x640.onnx --labels labels.txt --name Helmet --index 10 --calib ~/site-photos --install http://192.168.1.20:8080
```

The same run without prompts:

```bash
wisecon make --onnx best.onnx --labels labels.txt --name Helmet --index 10 --calib ./site-photos --install auto
```

### Use the browser tool instead

```bash
wisecon imager --calib ./site-photos
```

Opens `http://127.0.0.1:8095`: choose the model and class file, pick a camera, press Make. The result card shows the verdict, the file, a step checklist, the equivalent command line, a downloadable response file and a support bundle.

### Try it without a camera

```bash
wisecon daemon --source ./sample-images --port 8080 --autostart    # PC simulator with the camera API
wisecon cameras                                                     # it answers discovery like a real camera
```

## How it works

Every front end calls `compile_request()`, which runs four stages and reports each one back.

| Stage | What happens | Stops the run when |
|---|---|---|
| 1 Check | Parse ONNX. Require opset ≥ 11, one static NCHW input, input size equal to `model.cfg`, class count derived from the output shape equal to the number of labels. | Any mismatch. The message names the value found and the value expected. |
| 2 Convert | Target `pc`: static INT8 quantisation with onnxruntime (QDQ, Conv/MatMul only, per-channel when opset ≥ 13, up to 200 calibration images). Other targets: the vendor toolchain configured by `WSDK_TC_<TARGET>`. The converted model is opened once; if it fails to load the package falls back to FP32 and says so. | Toolchain error. Its stdout/stderr are kept in the job record. |
| 3 Verify | Run the FP32 original and the converted model on the same images and compare boxes. No ground truth needed. If no verification folder is given, 20 of the calibration images are used. | Never. The verdict is attached to the package. |
| 4 Package | Write the tar.gz with manifest, hashes and, when a licence is present, an HMAC-SHA256 signature. | Never. |

Verdicts:

| Verdict | Criteria | Meaning for the user |
|---|---|---|
| PASS | box match ≥ 90 % and mean IoU ≥ 0.9 | Install it. |
| WARN | box match ≥ 75 %, or INT8 requested but FP32 shipped | Works, but add site photos for calibration or accept FP32 speed. |
| FAIL | below WARN, or the reference model found nothing | Not installed by the tools. Rebuild with `--no-quantize`. |
| NOEVAL | no images available for verification | Package built; verdict unknown. |

## The package

```
010_Helmet_1_640x384.wpk           slot 10, name Helmet, version 1, input 640x384
├── manifest.json                  name, index, version, target, backend, input size, classes,
│                                  file hashes, compile info (quantisation, warnings, verdict, report), signature
├── model.onnx | model.bin         converted model
├── model.cfg                      input size, normalisation, decode method, thresholds
├── labels.txt                     one class per line, training order
└── postproc.py                    optional custom decoder
```

The file name is derived from the manifest and is checked on the camera. The index is the device slot: installing another package with the same index replaces the previous one, which is kept for `rollback`.

## Deploying to a camera

| Path | How | Confirmation |
|---|---|---|
| LAN | `wisecon make … --install auto` or pick the camera in the prompts/Imager. The tool uploads, starts the model and waits until the camera reports processed frames. | `[2/2] First frames ✓` with frame count and inference time |
| Camera web page | Upload the `.wpk` in the Models tab of the camera's own page. | Model appears as running |
| Memory card | Copy the `.wpk` to the card root. The daemon (`--sd DIR`) installs each file once and writes `<name>.result.txt` next to it. | `OK` or `FAIL <reason>` in the result file |

On the camera, every path goes through the same install: signature and hash verification, slot replacement with the previous version kept, a load check that refuses a model which cannot open, then start. The desired run state is persisted so a reboot brings back exactly the models that were running.

## Licensing and signing

Production cameras accept signed packages only. A licence is a one-line file `<customer_id> <sign_key>`. Put it at `~/.wisecon/license.txt`, pass `--license FILE`, or upload it in the Imager; from then on every package is signed. Without a licence the tools build an unsigned **test-only** package and say so; development daemons accept it, licensed cameras refuse it with a hint.

## Command reference

```
wisecon make      [--onnx F --labels F --name N --index I] [--target T] [--no-quantize] [--calib DIR] [--eval DIR]
                  [--license F] [--out DIR] [--install URL|auto] [--sd DIR]
                  [--response-file F.ini] [--export-response-file F.ini] [--export-logs DIR] [--print-command] [--list-cameras] [-i]
wisecon imager    [--port 8095] [--out DIR] [--calib DIR] [--eval DIR] [--license F] [--no-browser]
wisecon cameras   list cameras answering discovery on this network
wisecon daemon    --source <folder|video|rtsp://> [--port 8080] [--autostart] [--sd DIR] [--license-key K] [--no-discovery]
wisecon serve     [--port 8090] --calib DIR --eval DIR --keys FILE        hosted compile service
wisecon pack      package files you already have, no conversion
```

Response files make a GUI choice repeatable from a script:

```ini
; wisecon make --response-file helmet.ini
[model]
onnx = best.onnx
labels = labels.txt
name = Helmet
index = 10
[camera]
target = pc
quantize = 1
calib = ./site-photos
[after]
install = auto
```

Environment variables: `WSDK_LICENSE` (licence file), `WSDK_CALIB`, `WSDK_EVAL`, `WSDK_SERVER` and `WSDK_API_KEY` (hosted service), `WSDK_TC_NT98566` and friends (vendor toolchain command templates), `WSDK_JOBS_DIR`.

## Supported targets

| Target | Device | Status |
|---|---|---|
| `pc` | onnxruntime simulator on the build machine | Complete. Used for development and for every test in CI. |
| `nt98566`, `nt9869x` | Wisecon cameras on Novatek NPU | Pipeline, package and daemon API in place; conversion waits for the vendor toolchain (`WSDK_TC_<TARGET>`) and the board daemon. |
| `en683`, `en675` | Eyenix NPU | Same as above. |

## Camera API

The daemon serves a management page at `/`, plus:

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health`, `/api/diag`, `/api/report.zip` | status, diagnostics, support report |
| GET | `/api/models` | installed models with state, statistics, settings and compile verdict |
| POST | `/api/upload?name=<file>.wpk` | install (body = file); refused with a reason when the model does not load |
| POST | `/api/models/<id>/start` `stop` `remove` `rollback` | run control without restart |
| POST | `/api/models/<id>/settings` | classes, zones, minimum score, test mode |
| GET | `/events` | server-sent events with normalised boxes and zone hits |
| GET | `/stream.mjpg`, `/snapshot.jpg` | video with overlays |
| UDP 18080 | `WISECON-DISCOVER 1` | discovery reply `{host, url, version, target, running, models, requires_signature}` |

Full details in [docs/API.md](docs/API.md).

## Repository layout

```
wsdk/            the SDK: pkg, compile_server, toolchains, eval, compile (CLI), imager, daemon, discover, backends, postproc, support, cli
wsdk/web/        management page, Imager page, job page
wsdk/defaults/   default model.cfg (YOLOv8, 640x384)
examples/        demo script, COCO labels
tests/           unit tests, smoke test, browser checks (CDP), 43 user-situation scenarios
deploy/          Dockerfile for the compile service, systemd unit, PyInstaller launcher
docs/            specification, API, architecture, testing, operations, design notes
```

## Testing

```bash
python tests/test_pkg.py          # unit: package format, signing, quantisation safety
bash tests/smoke.sh               # end to end: service, daemon, SD card, discovery, terminal tool, licence
make imager-test ui-test          # browser checks of the Imager and the management page (headless Chrome)
bash tests/scenarios/run.sh       # 43 situations a user can get into, each with the expected message
```

CI runs all of the above on every push, installs the package and drives it from outside the checkout, and uploads the wheel. See [docs/TESTING.md](docs/TESTING.md).

## Status

This is a working prototype of the full user path on the `pc` target. What is still missing before it ships on a camera:

- Vendor toolchain integration and the C daemon for the Novatek NPU; the verification stage then moves onto the board.
- A guided way to collect calibration photos from the camera itself.
- Automatic `model.cfg` suggestions for models other than YOLOv8.
- ONVIF Profile M metadata, rules (intrusion, line crossing, counting), authentication and HTTPS on the daemon.

Design background: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DESIGN-FROM-SDKMANAGER.md](docs/DESIGN-FROM-SDKMANAGER.md), [docs/UX-RESEARCH.md](docs/UX-RESEARCH.md), [docs/DOGFOOD-2026-12-19.md](docs/DOGFOOD-2026-12-19.md).

## License

Proprietary prototype by Wisecon. All rights reserved. The repository is public for review; contact Wisecon before reuse.
