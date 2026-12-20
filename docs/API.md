# API

## Camera daemon (aid)

Auto-discovery: send `WISECON-DISCOVER 1` to UDP 18080 and it replies with one line of JSON, `{host, url, version, target, running, models}` (`python -m wsdk.discover`). `--no-discovery` turns it off.

Slot rule: the package `index` is the device slot. Uploading to the same index replaces what is there, whatever the name or version, and one previous package is kept in `_prev/<index>/`. `rollback` restores the previous package of that slot with its original id (the `id` in the reply may change). The file name is `NNN_Name_V_WxH.wpk` and must match the package content. On restart, `--autostart` turns on only the models that were running last.
| Method | Path | Content |
|---|---|---|
| GET | `/` | Admin page (Status, Live, Models, Events, Maintenance, Korean/English). Single HTML + `/pico.min.css`, no external requests |
| GET | `/api/health` | Version, target/backend, uptime, clock (`clock_ok`), time since the last input frame, running model count, error count, `ok` |
| GET | `/api/diag` | health + 100 errors + 50 recent events + settings (for support) |
| GET | `/api/report.zip` | Support report in one file: diag.json, events.json, snapshot.jpg, settings.json per model |
| GET/POST | `/api/setup` | First-setup state `{done, model, time_to_first_detection_s, lang, ts}`. If not `done`, the admin page opens the setup wizard automatically |
| GET | `/api/models` | Installed model list: status, statistics, `settings`, `has_prev`, `installed_at`, compile information and verdict |
| POST | `/api/upload?name=<file>.wpk` | Body = file. Installs after verification and a **load check** (a model that does not open is refused with `{"error":"install refused: …"}`, and the previous version is restored). The same id is replaced, and the previous version is kept as `.prev` |
| POST | `/api/models/<id>/start` `stop` `remove` `rollback` | Run control. No restart |
| POST | `/api/models/<id>/settings` | JSON: `classes` (label array, or null = all), `zones` ([{name, points:[[x,y]…] 0..1}]), `test` (bool), `min_score` (only at or above the package threshold). Saved to `settings.json` in the model directory |
| POST | `/api/models/<id>/test-alarm` | Publishes 1 fake detection to all outputs (`test:true, alarm:true`). For checking integrations |
| GET | `/api/events?model=&label=&limit=&test=0` | 300 recent detections with thumbnails (in memory, 1 per second per model) |
| GET | `/api/events/<id>.jpg` | Event thumbnail (320px, with boxes) |
| POST | `/api/feedback` | `{comment, category, model?, attach:{diag,snapshot,events}, seq?}` → kept in camera `feedback/<ts>/` + forwarded to service `/feedback`. `category=seq` is the one-question difficulty score (1..7) |
| GET | `/events` | SSE metadata. Objects carry `zone`, and in test mode events carry `test:true` |
| GET | `/stream.mjpg` `/snapshot.jpg` | Overlay video. `?scores=0` (hide scores and speed) `?zones=0` `?names=0` |

## Compile service
| Method | Path | Content |
|---|---|---|
| GET | `/` | Service and toolchain information |
| POST | `/compile` | multipart: `onnx` `cfg` `labels` [`postproc`], fields `name` `index` `version` `target=pc|nt98566|nt9869x|en683|en675` `quantize=1` `eval=1` (default 1). Header `X-Api-Key`. Response = .wpk, headers `X-Manifest`, `X-Job-Id`, `X-Job-Url` (absolute URL). Client: `python -m wsdk.compile` |
| GET | `/jobs/<id>` | Job page: verdict banner (PASS/WARN/FAIL/no evaluation) → accuracy (against FP32) → speed → operator placement table (reason column) → next steps. A failed job shows what/why/how/doc |
| GET | `/jobs/<id>.json` | Raw job record |
| GET/POST | `/feedback` | Inbox list / reports sent by cameras |

### Error format (all 4xx/5xx)
```json
{"error": {"what": "settings size differs from the model input",
           "why": "model 640x384, settings file 640x640",
           "fix": "Leave --cfg out and the settings follow the model. Or set WIDTH=640 HEIGHT=384 in your file, or export the model again",
           "doc": "docs/SPEC-wpk.md", "job": "aa614264abfa", "job_url": "/jobs/aa614264abfa"}}
```
Preflight check (before the queue, a few seconds): ONNX parsing, opset ≥ 11, 1 input, NCHW, static size, cfg WIDTH/HEIGHT match. Errors on the user side are 400, errors on the service side are 500 ("It is not caused by your input").

### Verdict criteria
PASS: box match ≥ 0.9 and mean IoU ≥ 0.9 · WARN: box match ≥ 0.75, or INT8 was requested but FP32 was produced (no calibration images / the quantised result failed to load) · FAIL: below that · NOEVAL: `eval=0` or no evaluation images.
Quantisation safeguards: with opset < 13 it uses per-tensor quantisation (per-channel needs opset 13), it opens the quantised result with onnxruntime, and on failure it falls back to FP32 and records the reason in `compile.warnings`. Fewer than 50 calibration images also gives a warning.
A precision fallback is never silent: operators left in FP32 appear in the table with the reason.

## Customer CLI
```
wsdk.pack    --model m.onnx --cfg c.cfg --labels l.txt --name N --index 2 [--sign-key K --key-id ID]
wsdk.eval    --ref fp32.onnx --wpk out/002_N_1_640x384.wpk --images data/eval   # box match, score difference
wsdk.daemon  --source <folder|video|rtsp> [--license-key K]                     # PC sim = same API as the camera
```
