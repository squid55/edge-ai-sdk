# Site Photos and Accuracy

The step people skip, and the one that decides whether the model works on the camera.

## Why photos are needed

The camera's AI processor runs models in 8-bit integers (INT8). Converting from the trained model means deciding, for every layer, which range of values to keep. The converter decides by running real images through the model and watching. Give it images like the ones the camera will see and it picks good ranges. Give it nothing and it cannot convert at all.

## What to put in the folder

- 50 to 200 `.jpg` files. Fewer than 50 works but the tool warns you.
- From the actual site if you can: same camera height, same lighting, day and night if both matter.
- Images with the objects in them, and some without.
- No annotation. Plain images.

Images from your training set are a reasonable start. Photos from the installed camera are better.

```bash
wisecon make ... --calib ./site-photos
```

## What happens without them

```
┌─ Package created, check the note ──────────────────────────────────────────────────────────┐
│ ~/hardhat/out/020_HardHat_1_640x384.wpk  10.0 MB                                           │
│ Verdict WARN: built as FP32: no calibration images, so the package is FP32 instead of INT8 │
│ FP32, unsigned (test only)                                                                 │
└────────────────────────────────────────────────────────────────────────────────────────────┘
```

The package is built at full precision and marked WARN. It is accurate and it runs on the simulator. On a real camera it will be slow or will not run on the AI processor at all. Treat this as "not finished", not as an error.

## How accuracy is judged

After converting, the SDK runs both the original and the converted model on the same images and compares the boxes. It needs no ground truth: the original model is the reference.

| You give | Images used for the verdict |
|---|---|
| `--eval DIR` | Up to 200 images from that folder |
| `--calib DIR` only | 20 of the calibration images |
| Neither | None. The verdict is "not judged" |

Using separate images for `--eval` is a stricter test, because the converter never saw them. If you have enough photos, split them: most into `--calib`, 30 to 50 into `--eval`.

## If the verdict is WARN or FAIL

In order of how often it helps:

1. Add more photos, and more varied ones. A folder of near-identical frames calibrates badly.
2. Use photos from the real site instead of the training set.
3. Re-export with `opset=13` if you used an older one. The tool says so: `opset 12: per-channel quantisation is not possible`.
4. Build with `--no-quantize` to confirm the model itself is fine, then come back to 1.

See [Reading the Result](result.md) for what the numbers mean.
