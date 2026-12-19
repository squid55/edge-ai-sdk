# FAQ

**Do I have to convert my `.pt` file first?**
No. Give it to `wisecon make` or the Imager. It is exported on your PC.

**Does my model get uploaded anywhere?**
No. `wisecon make` and `wisecon imager` do all the work on your PC. Only if you choose the hosted service with `--server` does the model leave the machine.

**Do I need annotated data?**
Not for the SDK. Site photos and verification images are plain images. You need annotations only to train the model in the first place.

**My model is 640 × 640, not 640 × 384. Does it work?**
Yes. The settings follow the model's input size. A wide size is faster on camera video; the tool tells you how much.

**Which models work?**
Detection models with the YOLOv8 output layout: YOLOv8, YOLO11, YOLOv5u, as `.pt` or `.onnx`. Classification, segmentation and pose models are not supported in this version.

**The verdict is PASS but detection is poor. Why?**
The verdict compares the converted model with your original. It measures what conversion lost, not how good the original is. Test the original on your scene.

**INT8 is not faster in the result. Is something wrong?**
No. The time shown is measured on your PC, where INT8 brings no speed. The camera's AI processor is where it matters.

**How many models can one camera run?**
Several, one per slot. Each one takes processor time, so frame rate drops as you add models.

**Can I replace a model while the camera is recording?**
Yes. Installing does not reboot the camera, and a package that fails to load never replaces the working one.

**I built on one PC. Can I install from another?**
Yes. Copy the `.wpk` file. It is complete on its own.

**Where does the tool keep its files?**
In `~/.wisecon`: your last answers, the licence, job records, and the simulator's installed models. Deleting the folder resets the tool.

**Can I use it on Windows or macOS?**
It is developed and tested on Linux. The other systems are expected to work from Python but are not tested yet.

**Is the package encrypted?**
It is signed, not encrypted. Anyone holding the file can read the model inside. Keep `.wpk` files as carefully as the model itself.
