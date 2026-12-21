# .wpk package spec v1

tar.gz. File name `NNN_Name_V_WxH.wpk` (NNN slot number, Name alphanumeric, V version, WxH input size).

| Member | Required | Content |
|---|---|---|
| `manifest.json` | ○ | Below |
| `model.onnx` / `model.bin` / `model.nvtm` | ○ (one) | Model per backend. onnx = PC sim, bin = Novatek `nvt_model.bin` |
| `model.<ext>.enc` | in place of the model | With `--protect`: the model encrypted with a key made from the licence. Layout in `wsdk/protect.py` |
| `model.cfg` | ○ | key=value. Pre- and post-processing parameters (see the header of `wsdk/pkg.py`) |
| `labels.txt` | ○ | Class names, line number = class number |
| `prepost.so` | △ | When OPERATION=CUSTOM, for a camera target. The vendor's pre/post-processing library built for the camera ([PREPOST.md](PREPOST.md)) |
| `prepost.pc.so` | △ | When OPERATION=CUSTOM. The same library built for a PC: used for the verdict and by the simulator, never loaded by a camera |
| `postproc.py` | △ | Simulator only, older form. `decode(outputs, cfg, labels, geom, size)` |

manifest.json:
```json
{"format":"wpk/1","name":"ObjectDetection","version":1,"index":2,
 "backend":"onnx|vendor_ai|vendor_ai3","target":"pc|nt98566|nt98530|...",
 "input":{"width":640,"height":384},"operation":"YOLO","classes":80,
 "prepost":{"abi":1}, "protect":{"alg":"chacha20","key_id":"cust-01","file":"model.onnx.enc"},
 "created":"...","compile":{"toolchain":"...","quantized":true,"report":{...}},
 "files":{"model.onnx":{"sha256":"...","bytes":123}, ...},
 "signature":{"alg":"hmac-sha256","key_id":"cust-01","value":"hex"}}
```

- Verification before install: member path safety, the hash of every file, presence of the model file, and the signature (if a key is configured).
- Signed data: the byte string made by joining `name:sha256\n` for the `files` entries in name order. v1 is HMAC-SHA256 (customer secret key); the product uses ed25519 (signed with the customer private key, public key on the camera).
- Compatibility: a camera refuses the install if `backend` and `target` do not match its own.
- `prepost` is present only when the package carries a library; `abi` is the interface version of `include/wisecon_prepost.h` it was built for. Both library files are in `files`, so the hashes and the signature cover them.
