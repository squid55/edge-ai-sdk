---
hide: [toc]
title: Wisecon Developer
---

# Wisecon Edge AI SDK

Put your own detection model on a Wisecon camera. One command, on your own PC. The model is not uploaded anywhere.

```bash
curl -fsSL https://squid55.github.io/edge-ai-sdk/install.sh | sh
```

Then type `wisecon`. There are two ways to work, and they do the same thing.

**In the terminal** (`wisecon`, then `wisecon make`): [Terminal, wisecon make](make.md)

![The wisecon command on a terminal: the Wisecon Edge AI SDK start screen with its menu](img/wisecon-cli.png)

**In the browser** (`wisecon imager`): [Browser, wisecon imager](imager.md)

![The Wisecon Edge AI Imager page in a browser: choose the model, choose the camera, press Make package](img/wisecon-imager.png)

[Download](download.md){ .md-button .md-button--primary }
[Developer Guide](welcome.md){ .md-button }
[Quick Start](quick-start.md){ .md-button }

---

## Three steps

<div class="grid cards" markdown>

-   **1. Install**

    ---

    One line in a terminal. No Python setup, no account.

    [Download](download.md)

-   **2. Build**

    ---

    `wisecon make` asks a few questions, converts your model and tells you whether it still detects the same objects.

    [Terminal](make.md) · [Browser](imager.md)

-   **3. Deploy**

    ---

    Send the package to a camera over the network, through its web page, or on a memory card.

    [Putting It on a Camera](deploy.md)

</div>

```
$ wisecon make
[1/4] Check            ✓  1.1s  opset 13, input 640x384, 2 classes, 263 operations
[2/4] Convert INT8     ✓ 23.4s  64 Conv/MatMul to INT8, 199 operations stay FP32
[3/4] Verify           ✓  5.5s  PASS  box match 98%, IoU 0.93
[4/4] Package          ✓  0.0s  signed, demo

┌─ Package created ───────────────────────────────┐
│ ~/hardhat/out/020_HardHat_1_640x384.wpk  2.5 MB │
│ Verdict PASS: box match 98%, IoU 0.93           │
└─────────────────────────────────────────────────┘
[1/2] Install          ✓  0.4s  020_HardHat_1_640x384 running
[2/2] First frames     ✓  1.0s  the camera is processing: 5 frames, inference 53.6 ms
```

## All pages

Every page of this guide, one click away. The same list is in the menu on the left of every page.

| Page | What it answers |
|---|---|
| **Introduction** | |
| [Welcome](welcome.md) | What the SDK is, which version this guide covers, what works today |
| [Quick Start](quick-start.md) | Five steps from nothing to a model running on the simulator |
| **Architecture** | |
| [SDK Architecture](architecture.md) | Which parts are Wisecon software and which come from somebody else |
| [Terms](terms.md) | The words this guide and the tool use |
| **Preparing** | |
| [Preparing Your Model](prepare-model.md) | What happens to a `.pt` or ONNX file and what to check first |
| [Site Photos and Accuracy](calibration.md) | Why photos from the site decide whether the model works on the camera |
| [Your Own Pre/Post-Processing](own-library.md) | How a model vendor supplies its own code around the model |
| [Where the Time Goes](performance.md) | The per-stage timing report of the camera program |
| [Fast and Accurate on the Camera](optimization.md) | What to change, in which order, when a model is slow or inaccurate |
| **Building a Package** | |
| [Terminal, wisecon make](make.md) | Every question `wisecon make` asks and what to answer |
| [Browser, wisecon imager](imager.md) | The same work on one page in your browser |
| [Reading the Result](result.md) | The result block, line by line |
| **Deploying** | |
| [Putting It on a Camera](deploy.md) | Three ways to get the package onto a camera |
| [Licence and Signing](licence.md) | Why a production camera only runs signed packages |
| [Working Without a Camera](simulator.md) | The camera's software running on your PC |
| **Automation** | |
| [Scripts and CI](automation.md) | Running a build unattended with flags |
| **Help** | |
| [Troubleshooting](troubleshooting.md) | Find the message you got and its fix |
| [FAQ](faq.md) | Short answers to common questions |
| **Reference** | |
| [Command Reference](cli.md) | Every `wisecon` command |
| [Camera API](api.md) | Reading detections from a camera over HTTP |
| [Download](download.md) | Install, requirements, versions |

![Wisecon Edge AI SDK stack](img/sdk-stack.svg)
