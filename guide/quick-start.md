# Quick Start

Five steps from nothing to a model running on the simulator. Each step shows what you should see.

## 1. Install

You need 64-bit Linux (Ubuntu 22.04 or newer).

```bash
curl -fsSL https://squid55.github.io/edge-ai-sdk/install.sh | sh
wisecon --version
```

```
wisecon 0.6.0
```

Other ways to install are on the [Download](download.md) page.

??? failure "`wisecon: command not found`"
    The command was put in `~/.local/bin`, which is not on your `PATH`. Run `export PATH="$HOME/.local/bin:$PATH"` and add that line to `~/.bashrc`.

## 2. Start a camera

No camera yet? Start the simulator in a second terminal. Give it any folder of `.jpg` images as its video.

```bash
wisecon daemon --source ./some-images --port 8080 --autostart
```

## 3. Check that your PC sees it

```bash
wisecon cameras
```

```
http://192.168.1.20:8080     my-pc                    v0.6.0 pc models 0 running 0
```

The columns are address, host name, version, target, models installed, models running. If nothing is printed, see [No camera found](troubleshooting.md#no-camera-is-found).

## 4. Build and send

You need your model file: the `.pt` from training, or an `.onnx`. Details are in [Preparing Your Model](prepare-model.md).

```bash
wisecon make
```

The tool asks its questions. Press Enter to accept the value in brackets. The questions are explained one by one in [Terminal, wisecon make](make.md).

## 5. Look at the result

```
[1/4] Check            ✓  1.1s  opset 13, input 640x384, 2 classes, 263 operations
[2/4] Convert INT8     ✓ 23.4s  64 Conv/MatMul to INT8, 199 operations stay FP32
[3/4] Verify           ✓  5.5s  PASS  box match 98%, IoU 0.93  (40 images, on this PC 57.7 to 62.7 ms)
[4/4] Package          ✓  0.0s  unsigned (test only)

┌─ Package created ──────────────────────────────────────────────┐
│ ~/hardhat/out/020_HardHat_1_640x384.wpk  2.5 MB                │
│ Verdict PASS: box match 98%, IoU 0.93                          │
│ INT8, 62.7 ms on this PC (for reference), unsigned (test only) │
└────────────────────────────────────────────────────────────────┘
[1/2] Install          ✓  0.4s  020_HardHat_1_640x384 running
[2/2] First frames     ✓  1.0s  the camera is processing: 5 frames, inference 53.6 ms

Done  33.1s   Live view http://192.168.1.20:8080/#live
```

Open the address after `Live view` in a browser to watch the boxes. What every line means is in [Reading the Result](result.md).
