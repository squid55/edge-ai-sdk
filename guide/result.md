# Reading the Result

Every run ends with the same block. This page goes through it line by line.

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
완료  33.1s  · 라이브 http://192.168.1.20:8080/#live  · 기록 ~/.wisecon/jobs/dacbb7247042.json
```

## The four stages

**[1/4] 검사 (Check).** What the tool read from your model: opset, input size as width × height, number of classes, number of operations. Check that the class count is what you expect.

**[2/4] 변환 (Convert).** How many operations were converted to INT8 and how many stayed FP32. It is normal for most of the count to stay FP32: the heavy operations (Conv, MatMul) are the ones converted, and they are where the time goes.

**[3/4] 정확도 판정 (Verify).** The verdict and the two numbers behind it, then in brackets the number of images used and the time per frame on your PC, original → converted.

**[4/4] 패키지 (Package).** Whether the package was signed and with which licence.

## The verdict

| Verdict | Rule | What to do |
|---|---|---|
| **PASS** | Box match at least 90 % and IoU at least 0.9 | Use it. |
| **WARN** | Box match at least 75 %, or the build fell back to FP32 | It runs. Read the reason on the same line. Usually: add site photos. |
| **FAIL** | Below that | The tool does not install it. See [If the verdict is WARN or FAIL](calibration.md#if-the-verdict-is-warn-or-fail). |
| **판정 없음** (not judged) | There were no images to compare on | Give `--calib` or `--eval`. |

**Box match 98 %** means: of every 100 objects the original model found, the converted model found 98 in the same place with the same class.

**IoU 0.93** means the matching boxes overlap almost exactly. 1.0 is identical.

!!! warning "PASS does not mean the model is good"
    The verdict compares the converted model with **your original model**. It tells you nothing was lost in conversion. If the original misses helmets, the converted one misses the same helmets and still gets PASS.

## The box

Line 1 is the file and its size. The file name is `slot_name_version_widthxheight.wpk`; do not rename it, the camera checks the name against the contents.

Line 3 gives the precision actually shipped. If you asked for INT8 and this says FP32, the lines below it say why.

Lines starting with `주의` are warnings. They do not stop anything but each one is worth reading once.

## The two camera steps

**[1/2] 카메라 설치.** The camera accepted the file and started the model. `실행 중` means running.

**[2/2] 첫 프레임 확인.** The camera has actually processed video with the new model. The time shown is per frame on that camera.

If this step says `20초 안에 프레임이 처리되지 않음`, the model is installed but the camera has no video coming in. Check the camera's video input, not the model.

## The last lines

`라이브` is the address of the live view. `기록` is the job record: a small file with everything about this run. Send it when asking for help.
