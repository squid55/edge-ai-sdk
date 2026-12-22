---
hide: [navigation, toc]
title: Wisecon Developer
---

# Wisecon Edge AI SDK

Put your own detection model on a Wisecon camera. One command, on your own PC. The model is not uploaded anywhere.

```bash
curl -fsSL https://squid55.github.io/edge-ai-sdk/install.sh | sh
```

Then type `wisecon`. This is what opens:

![The wisecon command on a terminal: the Wisecon Edge AI SDK start screen with its menu](img/wisecon-cli.png)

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

## Documentation

<div class="grid cards" markdown>

-   **Getting started**

    ---

    [Welcome](welcome.md) · [Quick Start](quick-start.md) · [Terms](terms.md)

-   **Your model**

    ---

    [Preparing Your Model](prepare-model.md) · [Site Photos and Accuracy](calibration.md)

-   **Results and errors**

    ---

    [Reading the Result](result.md) · [Troubleshooting](troubleshooting.md) · [FAQ](faq.md)

-   **Reference**

    ---

    [Command Reference](cli.md) · [Scripts and CI](automation.md) · [Architecture](architecture.md)

</div>

![Wisecon Edge AI SDK stack](img/sdk-stack.svg)
