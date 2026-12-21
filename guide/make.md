# Terminal, wisecon make

`wisecon make` with no arguments asks its questions in four groups, then runs. This page explains each question, what to answer, and what goes wrong.

Press Enter to take the value in brackets. Your answers are remembered for next time. Ctrl-C cancels at any point and nothing is written.

## 1/4 Model

```
? Model file (.onnx or .pt) [~/hardhat/best.pt]:
```

The path to your model, `.pt` or `.onnx`. If the tool found model files in the current folder it lists them with numbers; type a number or a path.

```
? Class names file (Enter = use the names stored in the model):
```

Press Enter. The names stored in the model are used. Give a `labels.txt` only to override them. If the model has no names in it, this question asks for the file and Enter is not accepted. See [Class names](prepare-model.md#class-names).

```
? Name (letters and digits) [HardHat]:
```

A short name. Letters and digits only, 32 at most. No spaces, no dashes. The rule exists because the name becomes part of a file name on the camera.

```
? Slot number (0-999, same number replaces) [10]:
```

Where on the camera this model lives. Pick any free number for a new model. Use the same number as before to replace a model with a newer version.

!!! tip "Running the command from the model's folder"
    Start `wisecon make` in the folder that holds your model. The file questions then offer your files by number and you never type a path.

## 2/4 Camera

```
  Find cameras     ✓  1.6s  1 found
   1) cam-lobby  http://192.168.1.20:8080  v0.7.0  PC simulator (onnx)  (default)
   2) No camera, only make the file
? Number [1]:
```

The tool looked for cameras on your network and lists them. Choose one, or choose the last line to only make the file.

If you choose a camera, the next line is information, not a question:

```
  Target: PC simulator (onnx)  (taken from the camera)
```

The package will be built for that camera's processor. If no camera was found, the tool asks you for the target instead; targets marked `(no toolchain on this PC)` cannot be built on this PC yet.

```
  Licence: none, the package will be unsigned (test only, runs on development cameras)
? Licence file (Enter = unsigned):
```

Press Enter to build an unsigned test package. If you have a licence file, type its path once; it is saved and used from then on. See [Licence and Signing](licence.md).

## 3/4 Options

```
? INT8 quantisation (fast on the camera, accuracy is verified) [Y/n]:
```

Answer Y. Answer n only to check that the model works at full precision.

```
? Calibration images folder (site photos, .jpg; Enter = none, build FP32) [~/hardhat/calib]:
  150 images
```

The folder of site photos. The tool prints how many it found. Pressing Enter with no folder switches the build to FP32. See [Site Photos and Accuracy](calibration.md).

```
? Verification images folder (Enter = verify on 20 calibration images):
```

A second folder of photos used only to judge accuracy. Optional. Enter is fine.

## 4/4 After

```
   1) Send to the camera and run  (default)
   2) Only make the file
   3) Copy to a memory card
? Number [1]:
```

What to do with the finished file. Option 1 sends it to the camera you chose, starts it, and waits until the camera reports that frames are being processed.

## Then it runs

```
Summary  best.pt (2 classes) to HardHat, slot 20, pc, INT8 (150 calibration images, verdict on 20 of them), install on http://192.168.1.20:8080
```

One line repeating what you chose, then the four stages. The last line printed is the command that repeats this exact run without questions:

```
Run again with the same settings: wisecon make --onnx best.pt --name HardHat --index 20 --calib calib --install http://192.168.1.20:8080
```

Copy it into a script. Continue with [Reading the Result](result.md).

## Things that surprise people

| What you see | Why |
|---|---|
| Step 2 takes 20 to 30 seconds | It runs every calibration image through the model. Normal. |
| The questions come back with last time's answers | Answers are stored in `~/.wisecon/last.json`. Type a new value to change one. |
| `wisecon make` in a script fails with `--onnx, --name, --index are required` | Without a terminal there is nobody to ask. Pass the three flags. |
| A line `Settings  fitted to the model: input 640x640` appears | Your model's input size differs from the usual 640 x 384. The settings were fitted to it. Nothing to do. |
| A line `.pt to ONNX` appears before stage 1 | You gave a `.pt` file. It is exported first, which takes a few seconds. |
| The speed shown barely changes between FP32 and INT8 | The time is measured on your PC, where INT8 is not faster. The gain is on the camera's AI processor. |
