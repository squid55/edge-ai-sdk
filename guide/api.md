# Camera API

A camera running your model answers over HTTP on port 8080. Your VMS, NVR or own program reads detections from it. The simulator answers the same way, so you can write the integration before you have a camera.

Boxes are fractions of the frame, `[x1, y1, x2, y2]` from 0 to 1, with the origin at the top left. Multiply by the frame width and height to get pixels.

## Detections as they happen

```
GET /events
```

A server-sent event stream: one line per processed frame and model. It stays open.

```bash
curl -N http://192.168.1.20:8080/events
```

```json
data: {"model": "020_HardHat_1_640x384", "name": "HardHat", "seq": 27145, "ts": 1797815608.38,
       "infer_ms": 51.6,
       "objects": [{"box": [0.0463, 0.3254, 0.2148, 0.7232], "score": 0.818, "class": 0, "label": "Hardhat"}]}
```

| Field | Meaning |
|---|---|
| `model` | The installed package that produced this line |
| `seq`, `ts` | Frame number and time (seconds since 1970) |
| `infer_ms` | Time the model took on this frame |
| `objects` | Zero or more detections: `box`, `score` 0 to 1, `class` (line number in the class names, from 0), `label` |

In a browser or Node, read it with `EventSource`. In Python:

```python
import json, urllib.request
for line in urllib.request.urlopen('http://192.168.1.20:8080/events'):
    if line.startswith(b'data: '):
        event = json.loads(line[6:])
        for o in event['objects']:
            print(event['model'], o['label'], o['score'], o['box'])
```

## Recent detections

```
GET /api/events?model=<id>&label=<name>&limit=<n>
```

The last detections kept in memory (up to 300, at most one a second per model), newest first. They are lost on restart. `GET /api/events/<id>.jpg` gives the small picture of one event with its boxes.

## Video with boxes

| Path | Gives |
|---|---|
| `/stream.mjpg` | Live video with the boxes drawn, as MJPEG |
| `/snapshot.jpg` | One frame with the boxes drawn |

Add `?scores=0` to hide scores and speed, `?names=0` to hide class names.

## Health

```
GET /api/health
```

```json
{"version": "0.6.3", "backend": "onnx", "target": "pc", "uptime_s": 2849, "clock_ok": true, "running": 1,
 "source": {"seq": 27146, "frame_age_s": 0.03},
 "models": [{"id": "020_HardHat_1_640x384", "state": "running",
             "stats": {"frames": 7802, "infer_ms": 53.7, "post_ms": 1.48}, "error": ""}]}
```

Worth watching: `frame_age_s` above 2 means no video is coming in; a model whose `state` is not `running`; `infer_ms` growing over time.

## Models

| Method and path | Does |
|---|---|
| `GET /api/models` | Lists installed models with state, input size, class names and the verdict from the build |
| `POST /api/upload?name=<file>.wpk` | Installs a package; the body is the file. Same slot replaces, the previous one is kept |
| `POST /api/models/<id>/start` | Starts a model |
| `POST /api/models/<id>/stop` | Stops it |
| `POST /api/models/<id>/rollback` | Puts the previous package of that slot back |
| `POST /api/models/<id>/remove` | Removes it |

`<id>` is the package file name without `.wpk`, for example `020_HardHat_1_640x384`.

```bash
curl -X POST --data-binary @020_HardHat_1_640x384.wpk \
     "http://192.168.1.20:8080/api/upload?name=020_HardHat_1_640x384.wpk"
```

A refused install answers with status 400 and `{"error": "..."}` saying why: wrong camera type, unsigned package on a production camera, a file name that does not match the contents, or a model the camera cannot open. In the last case the previous package is put back.

## Finding cameras

Send the text `WISECON-DISCOVER 1` as a UDP broadcast to port 18080. Each camera answers with one line of JSON: `host`, `url`, `version`, `target`, `running`, `models`. `wisecon cameras` does this for you.
