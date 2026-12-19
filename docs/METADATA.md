# Metadata v1

The daemon emits 1 event per inference. Transport: SSE `/events` (now), WebSocket (product), ONVIF Profile M (stage 2).

```json
{"model":"002_ObjectDetection_1_640x384","name":"ObjectDetection","seq":406,"ts":1797646580.41,"infer_ms":41.1,
 "objects":[{"box":[0.0888,0.565,0.3978,0.6959],"score":0.8723,"class":2,"label":"car"}]}
```

- `box` = [x1,y1,x2,y2], 0 to 1 relative to the original frame. Independent of stream resolution.
- `seq` = frame number, `ts` = capture time (seconds). Grouping the events of several models with the same seq gives a cascaded inference result.
- These fields are added in stage 2: `track_id`, `attributes`, `crop` (JPEG base64, for LPR), `rule` (intrusion and line-crossing events).
- ONVIF Profile M mapping: `tt:Frame/tt:Object/tt:Appearance/tt:Shape/tt:BoundingBox` + `tt:Class/tt:Type`. Coordinates are converted to ONVIF normalised (-1..1).
