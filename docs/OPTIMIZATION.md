# Making your model fast and accurate on the camera

What to change, in which order, when a model is too slow or loses accuracy. Everything here you can do yourself with the SDK's own tools.

## The loop

1. Measure: `aid --bench 300` on the camera ([Where the time goes](PERFORMANCE.md)).
2. Find the stage with the largest share.
3. Change one thing for that stage (sections below).
4. Build again and read the verdict: accuracy must still be PASS.
5. Measure again and compare with the saved `bench.json`.

One change at a time. Two changes at once hide which one helped.

## What needs a camera and what does not

| Question | PC | Camera |
|---|---|---|
| Did conversion keep the accuracy? (verdict) | Yes | |
| Does my library give the right boxes? | Yes | |
| Is my post-processing heavy compared with the built-in decoder? | Roughly | Yes |
| How long does the model take on the NPU? | No | Yes |
| Does it keep the FPS? How much memory? | No | Yes |

The PC time on the result box is for reference only. It says nothing about the camera.

## When `infer` is the largest stage

This is the usual case. In order of effect:

| Change | Effect | Cost |
|---|---|---|
| Smaller model of the same family (s to n) | About half the time per step down | Accuracy: retrain and compare |
| Smaller input | Time follows the pixel count: 640x384 has 60% of the pixels of 640x640 | Small objects are lost first |
| Input shaped like the picture | A 16:9 camera with a square model spends the rest on padding | None. Export `imgsz=384,640` |
| A family the small NPU runs fully | See the table below: attention layers fall back to slow paths | Retrain |
| Lower `FPS` in `model.cfg` | Does not shorten a frame; stops missed frames and frees the camera | Later detection |

Keep the model plain: convolution, ReLU, LeakyReLU or SiLU, pooling, resize, concat. Keep out of the model, and in the settings or your library: NMS, box decoding with `TopK`, `GridSample`, `ScatterND`, loops, variable sizes.

### Reference figures from the chip maker

The chip maker publishes inference times for its small NPU family. These are its figures, not measurements on a Wisecon camera, and the table does not state the input size. Use them to compare models with each other.

| Model | Chip column A (ms) | Chip column B (ms) | Memory B (MB) |
|---|---|---|---|
| MobileNetV2 (classifier) | 19.6 | 8.3 | 3.9 |
| YOLOv7-tiny | 38.8 | 50.0 | 9.9 |
| YOLOX-tiny | 55.2 | 67.4 | 6.2 |
| YOLOv5n | 88.1 | 56.9 | 9.2 |
| YOLOv8n | 96.2 | 59.4 | 6.9 |
| YOLOv8s | 190.1 | 128.7 | 14.8 |
| YOLOv8m | 381.7 | 293.8 | 27.8 |
| YOLO12n (attention) | 710.1 | 250.0 | 16.6 |

Column A is `52x_linear`, column B is `567_linear` in the public model zoo table. What to read from it:

- One step up in size (n, s, m) about doubles the time.
- YOLO12n is as small as YOLOv8n and takes 4 to 7 times as long: its attention layers do not suit this NPU.
- Transformer detectors (DETR, D-FINE) are not listed for the small family at all.

## When `post` is the largest stage

With the built-in decoder:

- Raise `CONF_TH`. Every candidate above it goes through sorting and overlap removal.
- Set `MAX_OBJECTS` to what the scene can hold.
- A smaller input also means fewer candidates (640x384 gives 5040, 640x640 gives 8400).

With your own library (`wpp_postprocess`):

- Compare the raw score with the threshold first. Do the box maths, `exp` and `sigmoid` only for candidates that pass. For a sigmoid score, compare the raw value with `logit(CONF_TH)` once instead of calling `sigmoid` thousands of times.
- Allocate in `wpp_create`, never per frame.
- No file access and no printing per frame. Log on errors only.
- Sort only the candidates that passed, and stop overlap removal at `MAX_OBJECTS`.
- Watch the time budget line of the report. Above 50% you get a warning; at 100% the model is stopped.

If `handoff` is a large part of `post`, the outputs are large: the daemon copies them to your library's process. Cut the model so it gives fewer or smaller outputs.

## When `pre` is the largest stage

`pre` exists only when your library has `wpp_preprocess`. If your model needs no more than a resize with padding, leave the function out: the camera then makes the model input itself. Keep it only for something the camera cannot do, such as a crop that follows the scene.

## Memory

The report gives the peak of the daemon and of your library's process. Your library's process has a limit (256 MB by default): above it, its allocations fail. The model's own memory on the NPU follows the model size: see the memory column above.

## Accuracy after conversion (INT8)

The camera runs the model in 8-bit integers. The verdict tells you what conversion cost: PASS is box match at least 90% and IoU at least 0.9 against your original model.

In order of how often it helps:

1. More calibration photos, and more varied: 50 to 200, from the real site, day and night ([Site Photos and Accuracy](../guide/calibration.md)).
2. Export with `opset=13`. Older opsets cannot be quantised per channel.
3. Outputs with one range each. A joined output that holds box coordinates (0 to 640) and scores (0 to 1) loses the scores. For YOLO heads the SDK splits it for camera targets; in your own model, give boxes and scores as separate outputs.
4. Keep the last `sigmoid` or `softmax` out of the model and in your library when scores come out crushed towards 0 or 1.
5. Build with `--no-quantize` once. If that is also wrong, the problem is in the model or the settings, not in conversion.
6. Train with the activations you will ship. ReLU and LeakyReLU keep their range under INT8 better than functions with long tails.

Check accuracy on separate images (`--eval`), not only on the calibration ones.

## Before you send a package

- [ ] Verdict PASS on images the converter has not seen
- [ ] `aid --bench 300` on the camera: 0 missed frames at your `FPS`
- [ ] 95th percentile of `total` below the frame period (100 ms at 10 fps)
- [ ] Own library: below 50% of the time budget, memory steady between two runs
- [ ] `bench.json` kept with the package version, to compare the next version against

## Limits of this guide

- No figure here was measured on a Wisecon camera yet. The loop and the tools are tested on a PC; reference figures per camera model will be added after the first board measurements.
- Per-layer time inside the NPU is not reported.
- The chip maker's converter runs inside the SDK's build. You do not run or tune it yourself.
