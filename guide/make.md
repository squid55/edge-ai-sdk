# Terminal, wisecon make

`wisecon make` with no arguments asks its questions in four groups, then runs. This page explains each question, what to answer, and what goes wrong.

Press Enter to take the value in brackets. Your answers are remembered for next time. Ctrl-C cancels at any point and nothing is written.

## 1/4 Model

```
? 모델 파일 (.onnx 또는 .pt) [~/hardhat/best.pt]:
```

The path to your model, `.pt` or `.onnx`. If the tool found model files in the current folder it lists them with numbers; type a number or a path.

```
? 클래스 이름 파일 (Enter = 모델에 들어 있는 이름 사용):
```

Press Enter. The names stored in the model are used. Give a `labels.txt` only to override them. If the model has no names in it, this question asks for the file and Enter is not accepted. See [Class names](prepare-model.md#class-names).

```
? 이름 (영문·숫자) [HardHat]:
```

A short name. Letters and digits only, 32 at most. No spaces, no Korean, no dashes. The rule exists because the name becomes part of a file name on the camera.

```
? 슬롯 번호 (0-999, 같은 번호면 교체) [10]:
```

Where on the camera this model lives. Pick any free number for a new model. Use the same number as before to replace a model with a newer version.

!!! tip "Running the command from the model's folder"
    Start `wisecon make` in the folder that holds your model. The file questions then offer your files by number and you never type a path.

## 2/4 Camera

```
  카메라 찾기      ✓  1.6s  1대
   1) cam-lobby  http://192.168.1.20:8080  v0.5.5  PC 시뮬레이터 (onnx)  (기본)
   2) 카메라 없이 파일만 만들기
? 번호 [1]:
```

The tool looked for cameras on your network and lists them. Choose one, or choose the last line to only make the file.

If you choose a camera, the next line is information, not a question:

```
  대상 장치: PC 시뮬레이터 (onnx)  (카메라에 맞춤)
```

The package will be built for that camera's processor. If no camera was found, the tool asks you for the target instead; targets marked `이 PC에 툴체인 없음` cannot be built on this PC yet.

```
  라이선스: 없음 → 서명 없는 시험용 패키지 (개발용 카메라에서만 돕니다)
? 라이선스 파일 (Enter = 서명 없이):
```

Press Enter to build an unsigned test package. If you have a licence file, type its path once; it is saved and used from then on. See [Licence and Signing](licence.md).

## 3/4 Options

```
? INT8 양자화 (카메라에서 빠름, 정확도 판정 포함) [Y/n]:
```

Answer Y. Answer n only to check that the model works at full precision.

```
? 보정 이미지 폴더 (현장 사진 .jpg, 없으면 Enter → FP32) [~/hardhat/calib]:
  150장
```

The folder of site photos. The tool prints how many it found. Pressing Enter with no folder switches the build to FP32. See [Site Photos and Accuracy](calibration.md).

```
? 정확도 판정 이미지 폴더 (Enter = 보정 이미지 20장으로 판정):
```

A second folder of photos used only to judge accuracy. Optional. Enter is fine.

## 4/4 After

```
   1) 카메라로 보내서 실행  (기본)
   2) 파일만 만들기
   3) 메모리 카드에 복사
? 번호 [1]:
```

What to do with the finished file. Option 1 sends it to the camera you chose, starts it, and waits until the camera reports that frames are being processed.

## Then it runs

```
요약  hardhat.onnx (2 클래스) → HardHat, 슬롯 20 · pc · INT8 (보정 150장) → http://192.168.1.20:8080
```

One line repeating what you chose, then the four stages. The last line printed is the command that repeats this exact run without questions:

```
같은 설정으로 다시: wisecon make --onnx hardhat.onnx --labels labels.txt --name HardHat --index 20 --calib calib --install http://192.168.1.20:8080
```

Copy it into a script. Continue with [Reading the Result](result.md).

## Things that surprise people

| What you see | Why |
|---|---|
| Step 2 takes 20 to 30 seconds | It runs every calibration image through the model. Normal. |
| The questions come back with last time's answers | Answers are stored in `~/.wisecon/last.json`. Type a new value to change one. |
| `wisecon make` in a script fails with `--onnx, --name, --index are required` | Without a terminal there is nobody to ask. Pass the three flags. |
| A line `설정 … 모델에 맞춤: 입력 640×640` appears | Your model's input size differs from the usual 640 × 384. The settings were fitted to it. Nothing to do. |
| A line `.pt → ONNX` appears before stage 1 | You gave a `.pt` file. It is exported first, which takes a few seconds. |
| The speed shown barely changes between FP32 and INT8 | The time is measured on your PC, where INT8 is not faster. The gain is on the camera's AI processor. |
