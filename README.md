# Wisecon Edge AI SDK

Turn a trained detection model into a package that runs on a Wisecon camera. One command, on your own PC. The model never leaves it.

[![CI](https://github.com/squid55/edge-ai-sdk/actions/workflows/ci.yml/badge.svg)](https://github.com/squid55/edge-ai-sdk/actions/workflows/ci.yml)
![version](https://img.shields.io/badge/version-0.7.0-blue)
![status](https://img.shields.io/badge/status-prototype-orange)

<p align="center"><img src="docs/img/wisecon-cli.png" alt="The wisecon command on a terminal: the Wisecon Edge AI SDK start screen with its menu" width="720"></p>

<p align="center"><img src="docs/img/sdk-stack.svg" alt="Wisecon Edge AI SDK stack: front ends, compile pipeline and package on your PC; camera daemon, runtime and inference backends on the camera" width="100%"></p>

## What you need

- Python 3.9+ on Linux.
- Your detection model: an Ultralytics `.pt`, or ONNX (static NCHW input, opset 11+). YOLOv8 is the tested path.
- Class names come from the model. `labels.txt` (one class per line, in training order) only if the model has none.
- 50 to 200 photos from the site, for INT8. Without them the package is built in FP32.

## Install

```bash
curl -fsSL https://squid55.github.io/edge-ai-sdk/install.sh | sh
```

Or from source: `pip install .`  ·  [Download page](https://squid55.github.io/edge-ai-sdk/download/)

## Use

```bash
wisecon make        # asks a few questions, builds the package, sends it to the camera
wisecon imager      # the same in a browser page
wisecon cameras     # cameras on this network
```

Without prompts:

```bash
wisecon make --model best.pt --name Helmet --index 10 --calib ./site-photos --install auto
```

The result is one file, `010_Helmet_1_640x384.wpk`, with a verdict:

| Verdict | Meaning |
|---|---|
| PASS | The converted model matches the original. Install it. |
| WARN | It works, but add more site photos, or it was built in FP32. |
| FAIL | Not installed. Rebuild with `--no-quantize`. |

## Put it on a camera

| Path | How |
|---|---|
| Network | `--install auto`, or pick the camera when asked. The tool waits until the camera has processed frames. |
| Camera web page | Upload the `.wpk` in the Models tab. |
| Memory card | Copy the `.wpk` to the card. The camera installs it and writes `<name>.result.txt`. |

`--index` is the slot on the camera. The same slot replaces the previous model, which is kept for rollback.

## Licence

Production cameras accept signed packages only. Put your licence file at `~/.wisecon/license.txt` or pass `--license FILE`. Without it the package is test-only.

## No camera at hand

```bash
wisecon daemon --source ./sample-images --port 8080 --autostart   # PC simulator with the camera API
```

## More

**[Developer Guide](https://squid55.github.io/edge-ai-sdk/)**: every question the tool asks, how to read the result, and what each error means.

[Package format](docs/SPEC-wpk.md) · [API](docs/API.md) · [Architecture](docs/ARCHITECTURE.md) · [Testing](docs/TESTING.md) · [Changelog](CHANGELOG.md)

Status: working prototype on the PC simulator. Novatek and Eyenix NPU targets wait for the vendor toolchain.

Proprietary prototype by Wisecon. All rights reserved.
