# .wpk package spec v1

tar.gz. File name `NNN_Name_V_WxH.wpk` (NNN slot number, Name alphanumeric, V version, WxH input size).

| Member | Required | Content |
|---|---|---|
| `manifest.json` | ○ | Below |
| `model.onnx` / `model.bin` / `model.nvtm` | ○ (one) | Model per backend. onnx = PC sim, bin = Novatek `nvt_model.bin` |
| `model.cfg` | ○ | key=value. Pre- and post-processing parameters (see the header of `wsdk/pkg.py`) |
| `labels.txt` | ○ | Class names, line number = class number |
| `postproc.py` / `postproc.so` | △ | When OPERATION=CUSTOM. `decode(outputs, cfg, labels, geom, size)` |

manifest.json:
```json
{"format":"wpk/1","name":"ObjectDetection","version":1,"index":2,
 "backend":"onnx|vendor_ai|vendor_ai3","target":"pc|nt98566|nt98530|...",
 "input":{"width":640,"height":384},"operation":"YOLO","classes":80,
 "created":"...","compile":{"toolchain":"...","quantized":true,"report":{...}},
 "files":{"model.onnx":{"sha256":"...","bytes":123}, ...},
 "signature":{"alg":"hmac-sha256","key_id":"cust-01","value":"hex"}}
```

- Verification before install: member path safety, the hash of every file, presence of the model file, and the signature (if a key is configured).
- Signed data: the byte string made by joining `name:sha256\n` for the `files` entries in name order. v1 is HMAC-SHA256 (customer secret key); the product uses ed25519 (signed with the customer private key, public key on the camera).
- Compatibility: a camera refuses the install if `backend` and `target` do not match its own.
