# Reading the Result

Every run ends with the same block. This page goes through it line by line.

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

Done  33.1s   Live view http://192.168.1.20:8080/#live   Record ~/.wisecon/jobs/dacbb7247042.json
```

## The four stages

**[1/4] Check.** What the tool read from your model: opset, input size as width x height, number of classes, number of operations. Check that the class count is what you expect.

**[2/4] Convert.** How many operations were converted to INT8 and how many stayed FP32. It is normal for most of the count to stay FP32: the heavy operations (Conv, MatMul) are the ones converted, and they are where the time goes.

**[3/4] Verify.** The verdict and the two numbers behind it, then in brackets the number of images used and the time per frame on your PC, original to converted.

**[4/4] Package.** Whether the package was signed and with which licence.

## The verdict

| Verdict | Rule | What to do |
|---|---|---|
| **PASS** | Box match at least 90 % and IoU at least 0.9 | Use it. |
| **WARN** | Box match at least 75 %, or the build fell back to FP32 | It runs. Read the reason on the same line. Usually: add site photos. |
| **FAIL** | Below that | The tool does not install it. See [If the verdict is WARN or FAIL](calibration.md#if-the-verdict-is-warn-or-fail). |
| **No verdict** | There were no images to compare on | Give `--calib` or `--eval`. |

**Box match 98 %** means: of every 100 objects the original model found, the converted model found 98 in the same place with the same class.

**IoU 0.93** means the matching boxes overlap almost exactly. 1.0 is identical.

!!! warning "PASS does not mean the model is good"
    The verdict compares the converted model with **your original model**. It tells you nothing was lost in conversion. If the original misses helmets, the converted one misses the same helmets and still gets PASS.

## The box

Line 1 is the file and its size. The file name is `slot_name_version_widthxheight.wpk`; do not rename it, the camera checks the name against the contents.

Line 3 gives the precision actually shipped. If you asked for INT8 and this says FP32, the verdict line says why.

Lines starting with `Note` are warnings. They do not stop anything but each one is worth reading once.

## The two camera steps

**[1/2] Install.** The camera accepted the file and started the model.

**[2/2] First frames.** The camera has actually processed video with the new model. The time shown is per frame on that camera.

If this step says `no frame processed in 20 s`, the model is installed but the camera has no video coming in. Check the camera's video input, not the model.

## The last lines

`Live view` is the address of the live view. `Record` is the job record: a small file with everything about this run. Send it when asking for help.
