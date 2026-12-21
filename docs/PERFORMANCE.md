# Where the time goes on the camera

The camera daemon (`aid`) times every frame in stages, so you can see what to change without asking Wisecon.

## Measure

```
aid --backend vendor_ai --bench 300 --bench-out bench.json --load /mnt/sd/010_Helmet_1_640x384
```

It runs 300 frames at the `FPS` of `model.cfg`, prints a table, and ends.

```
010_Helmet_1_640x384  640x384  backend vendor_ai  own library (post)
300 frames in 30.0 s: 10.0 fps of 10 asked, 0 missed. Back to back it could do 31.2 fps. First frame 41.0 ms

  stage        median       95%     worst   share
  frame        ...
  pre          ...
  infer        ...
  post         ...
  handoff      ...   (inside pre + post)
  emit         ...
  -----------------------------------------------
  total        ...

  memory: daemon 6.1 MB peak, library process 2.4 MB peak
  time budget: wpp_postprocess uses 4% of 200 ms (95%)
  - No stage stands out
```

| Stage | What it is | What you can change |
|---|---|---|
| frame | Getting the picture | Nothing: the camera's part |
| pre | Making the model input. Only when your library has `wpp_preprocess` | Leave it out if a plain resize is enough |
| infer | The model on the NPU | Input size, model size, operators the NPU does not run |
| post | Outputs to objects: the built-in decoder or your `wpp_postprocess` | `CONF_TH`, `MAX_OBJECTS`, fewer candidates, fewer outputs |
| handoff | Part of pre + post: passing data to your library's process | Smaller outputs |
| emit | Writing the result | Nothing |

The lines under the table say in words what the figures mean: frames missed, a stage that dominates, a library close to its time budget, frames that take far longer than usual.

## Other ways to read it

- `--bench-out FILE` and the `RESULT {...}` line on stdout carry the same report as JSON. `tests/perf_gate.py` compares it with a stored baseline.
- A running daemon answers `stats <model id>` on its control file, and `list` carries the same report.
- Every event line has `pre_ms`, `infer_ms` and `post_ms` of its own frame.

What to change for each stage: [Making your model fast and accurate](OPTIMIZATION.md).

## Limits

- The median, the 95th percentile and the worst case cover the last 1024 frames. The first frame is reported apart.
- No per-layer time inside the NPU.
- On the mock backend the infer figure means nothing. Not measured on a real camera yet, so there are no reference figures per camera model.
- `frame` and `pre` use a synthetic picture for now.
