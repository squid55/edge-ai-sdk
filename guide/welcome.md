# Welcome

This Developer Guide applies to the Wisecon Edge AI SDK version **0.5**, a working prototype that runs end to end on the PC simulator.

The SDK takes a detection model you trained on your own data and turns it into one package file that a Wisecon camera installs and runs. You do this on your own PC with one command. The model is not uploaded anywhere.

```
your model (ONNX) + class names + site photos
        │  wisecon make
        ▼
010_Helmet_1_640x384.wpk  +  a verdict: PASS, WARN or FAIL
        │  network, camera web page, or memory card
        ▼
the camera installs it into slot 10 and runs it
```

## Who this guide is for

You have a trained object detection model, or a dataset and the means to train one, and you want it running on a Wisecon camera. You do not need to know how the camera's processor works.

## How to read it

| If you want to | Read |
|---|---|
| See it work in five minutes | [Quick Start](quick-start.md) |
| Understand the words used here | [Terms](terms.md) |
| Export your model the right way | [Preparing Your Model](prepare-model.md) |
| Know what each question in the tool means | [Terminal, wisecon make](make.md) |
| Understand PASS, WARN and FAIL | [Reading the Result](result.md) |
| Fix an error message | [Troubleshooting](troubleshooting.md) |

## Devices supported by this version

| Target | Device | Status |
|---|---|---|
| `pc` | Simulator on your PC, same API as a camera | Complete |
| `nt98566`, `nt9869x` | Wisecon cameras with a Novatek processor | Waiting for the vendor converter |
| `en683`, `en675` | Cameras with an Eyenix processor | Waiting for the vendor converter |

Everything in this guide can be tried today with the `pc` target. See [Working Without a Camera](simulator.md).

!!! note "Language of the tool"
    The tool currently prints its messages in Korean, with a short English phrase in error titles. This guide quotes the messages exactly as printed and explains them in English.
