# SDK Architecture

![Wisecon Edge AI SDK stack](img/sdk-stack.svg)

Blue parts are Wisecon software. Grey parts come from somebody else: your own applications at the top, the processor vendors' runtimes at the bottom.

## On your PC

**Front ends.** Three ways to start the same work. `wisecon make` in a terminal, `wisecon imager` in a browser, and `wisecon serve` for a team that wants one shared build machine. They produce identical packages.

**Compile pipeline.** Four stages, always in this order.

| Stage | Question it answers | If the answer is no |
|---|---|---|
| 1 Check | Can this model run on the camera at all? | Stops with the reason and the fix |
| 2 Convert | Can it be made smaller and faster (INT8)? | Keeps full precision and tells you |
| 3 Verify | Does the converted model still find the same objects? | Marks the package WARN or FAIL |
| 4 Package | | |

**Package.** One `.wpk` file holding the model, its settings, the class names, checksums, the verdict and, with a licence, a signature.

## On the camera

**Camera daemon.** Receives the package, checks the signature and checksums, puts it in its slot, opens it once to be sure it loads, and starts it. The model that was in the slot before is kept so you can roll back.

**Runtime.** Feeds video frames to the model and turns its raw output into boxes, zone hits and events.

**Outputs.** A REST API, a live event stream and a video stream with the boxes drawn on it. Your VMS or NVR reads these. See [Camera API](api.md).

## What moves between the two

Only the `.wpk` file. It can travel over the network, through the camera's web page, or on a memory card. See [Putting It on a Camera](deploy.md).
