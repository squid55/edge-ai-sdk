# Terms

Words this guide and the tool use, in the order you meet them.

| Term | Meaning |
|---|---|
| **`.pt`** | The model file Ultralytics training produces (`best.pt`). The SDK takes it directly. |
| **ONNX** | A file format for trained models. Every training framework can export to it. The SDK converts a `.pt` to ONNX for you, or takes an `.onnx` file. |
| **labels.txt** | The class names, one per line, in the same order used for training. Line 1 is class 0. Optional: the names are normally read from the model. |
| **Package, `.wpk`** | The one file the SDK produces and the camera installs. |
| **Slot, `--index`** | A numbered place on the camera, 0 to 999. A camera can hold several models, one per slot. Sending a package to an occupied slot replaces what was there. |
| **Name** | A short label for the model, letters and digits only. It becomes part of the file name. |
| **Target** | Which kind of camera processor the package is built for. `pc` is the simulator. |
| **INT8, quantisation** | Storing the model's numbers as 8-bit integers instead of 32-bit floating point. The camera's AI processor needs this to run fast. It can cost a little accuracy, which is why the SDK measures it. |
| **FP32** | The model as trained, full precision. Always accurate, slow on a camera. |
| **Calibration images, site photos** | Ordinary photos from where the camera will be used. The converter looks at them to choose the 8-bit ranges. No annotation needed. |
| **Verification images** | Photos used to compare the converted model with the original. Also no annotation needed. |
| **Verdict** | PASS, WARN or FAIL: how closely the converted model agrees with the original. |
| **Box match** | Of the objects the original model finds, the share the converted model also finds in the same place. |
| **IoU** | How well two boxes overlap, from 0 to 1. |
| **Licence** | A small file from Wisecon that lets the SDK sign your packages. |
| **Test-only package** | A package built without a licence. Development cameras run it. Production cameras refuse it. |
| **Daemon** | The program on the camera that installs and runs packages. `wisecon daemon` is the same program running on a PC. |
| **Discovery** | How the tool finds cameras: it shouts on the local network and cameras answer. |
| **Job record** | A small file written for every build, successful or not, with everything needed to understand what happened. |
