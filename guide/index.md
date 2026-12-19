---
hide: [navigation, toc]
title: Wisecon Developer
---

# Wisecon Edge AI SDK

Put your own detection model on a Wisecon camera. One command, on your own PC. The model is not uploaded anywhere.

```bash
curl -fsSL https://squid55.github.io/edge-ai-sdk/install.sh | sh
```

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
[1/4] 검사             ✓  1.1s  opset 13, 입력 640×384, 2 클래스, 연산 263개
[2/4] 변환 INT8        ✓ 23.4s  Conv/MatMul 64개를 INT8로, 199개는 FP32
[3/4] 정확도 판정      ✓  5.5s  PASS  박스 일치율 98%, IoU 0.93
[4/4] 패키지           ✓  0.0s  서명 demo
┌ 파일이 만들어졌습니다 ───────────────────────────
│ ~/hardhat/out/020_HardHat_1_640x384.wpk  2.5 MB
└──────────────────────────────────────────────────
[1/2] 카메라 설치      ✓  0.4s  020_HardHat_1_640x384 실행 중
[2/2] 첫 프레임 확인   ✓  1.0s  카메라가 처리 중: 5 프레임, 추론 53.6 ms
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
