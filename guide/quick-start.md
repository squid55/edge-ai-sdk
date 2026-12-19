# Quick Start

Five steps from nothing to a model running on the simulator. Each step shows what you should see.

## 1. Install

You need 64-bit Linux (Ubuntu 22.04 or newer).

```bash
curl -fsSL https://squid55.github.io/edge-ai-sdk/install.sh | sh
wisecon --version
```

```
wisecon 0.5.6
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
http://192.168.1.20:8080     my-pc                    v0.5.5 pc 모델 0 실행 0
```

The columns are address, host name, version, target, models installed, models running. If nothing is printed, see [No camera found](troubleshooting.md#no-camera-is-found).

## 4. Build and send

You need two files: the model as `.onnx` and `labels.txt`. If you only have a `.pt` file, do [Preparing Your Model](prepare-model.md) first.

```bash
wisecon make
```

The tool asks its questions. Press Enter to accept the value in brackets. The questions are explained one by one in [Terminal, wisecon make](make.md).

## 5. Look at the result

```
[1/4] 검사             ✓  1.1s  opset 13, 입력 640×384, 2 클래스, 연산 263개
[2/4] 변환 INT8        ✓ 23.4s  Conv/MatMul 64개를 INT8로, 199개는 FP32
[3/4] 정확도 판정      ✓  5.5s  PASS  박스 일치율 98%, IoU 0.93  (40장, PC 57.7 → 62.7 ms)
[4/4] 패키지           ✓  0.0s  서명 없음 (시험용)
┌ 파일이 만들어졌습니다 ─────────────────────────────
│ ~/hardhat/out/020_HardHat_1_640x384.wpk  2.5 MB
│ 판정 PASS · 박스 일치율 98%, IoU 0.93
│ INT8 · PC에서 62.7 ms (참고) · 서명 없음 (시험용)
└────────────────────────────────────────────────────
[1/2] 카메라 설치      ✓  0.4s  020_HardHat_1_640x384 실행 중
[2/2] 첫 프레임 확인   ✓  1.0s  카메라가 처리 중: 5 프레임, 추론 53.6 ms
완료  33.1s  · 라이브 http://192.168.1.20:8080/#live
```

Open the address after `라이브` in a browser to watch the boxes. What every line means is in [Reading the Result](result.md).
