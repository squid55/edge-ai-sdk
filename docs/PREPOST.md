# Your own pre- and post-processing library

The built-in decoder covers a YOLO raw head. For any other model, the vendor of the model supplies the code that turns a frame into the model input and the model outputs into boxes. It is one C source, built into a shared library, and it travels inside the package.

Interface: [`include/wisecon_prepost.h`](../include/wisecon_prepost.h), version 1. Starting point: [`examples/prepost_yolov8`](../examples/prepost_yolov8).

## What to write

| Function | Required | Called |
|---|---|---|
| `wpp_abi_version` | yes | Before anything else. Return `WPP_ABI_VERSION` |
| `wpp_create` | yes | Once when the model starts. Read `model.cfg` and the class names, allocate, return a context |
| `wpp_preprocess` | no | Per frame. Crop, resize, letterbox, colour order. Leave it out and the camera resizes by `model.cfg` |
| `wpp_postprocess` | yes | Per frame. Model outputs in, boxes out (0..1 of the source frame) |
| `wpp_destroy` | yes | Once when the model stops |

Rules are at the top of the header: C linkage, no threads, no sockets, no files outside the package, no output to stdout, state in the context only.

Numeric normalisation (scale, mean) is not the library's job. It stays in `model.cfg` (`INPUT_SCALE`, `INPUT_MEAN`).

## Build it twice

| File | Built with | Used by |
|---|---|---|
| `prepost.pc.so` | this PC's compiler | The verdict and the simulator, on your PC |
| `prepost.so` | the camera's compiler | The camera |

```bash
cd examples/prepost_yolov8
make                                              # prepost.pc.so
make CROSS_COMPILE=arm-ca9-linux-gnueabihf-       # also prepost.so, with the prefix your camera SDK sets
```

A package for the simulator (`--target pc`) needs `prepost.pc.so` only.

## Put it in a package

Set `OPERATION=CUSTOM` in the settings file, then:

```bash
wisecon make --model model.onnx --labels labels.txt --cfg my.cfg --name Own --index 21 \
    --calib ./site-photos --prepost-pc prepost.pc.so [--target nt98566 --prepost prepost.so]
```

The verdict (PASS, WARN, FAIL) runs your library on this PC against the original model, so a wrong decode shows before the package reaches a camera.

## What the tool refuses

| Message | Fix |
|---|---|
| the PC build of the library is missing | Pass `--prepost-pc` |
| the camera build of the library is missing | Pass `--prepost` for a camera target |
| is built for a PC, not for the camera | Build `prepost.so` with `CROSS_COMPILE` |
| is not a shared library | Build with `-shared -fPIC` |
| does not export wpp_... | Mark the functions `WPP_EXPORT` |
| is built for interface version N | Build again with this SDK's header |
| The settings file says OPERATION=CUSTOM, and no library was given | Pass the library, or use the built-in decoder |

## On the camera

The camera daemon never loads your library into itself. It starts a helper process (`aid-prepost`) per model, and that process, before it loads the library:

- gives up the root user, core dumps and file growth, and takes a memory limit (`--prepost-mem-mb`, 256 MB);
- blocks, by a system call filter: sockets, new processes and threads, exec, signals to other processes, opening a file for writing, renaming and removing files.

Every call has a time budget (`--prepost-budget-ms`, 200 ms). A library that runs past it, crashes, or reports more objects than the buffer holds is stopped with the reason in the event stream, and only its own model stops. What the library prints goes to the daemon log, never into the results.

To see how long your library takes on the camera, and how close it is to the time budget, run `aid --bench` (`docs/PERFORMANCE.md`).

## Protecting the model

`--protect` (with a licence) encrypts the model inside the package with a key made from the licence. A camera or simulator that holds the same licence key opens it in memory; the package file and the memory card hold no readable model. It is one key per licence, not per camera, and it does not stop a person with full access to a camera that holds the licence.

## Limits today

- Not run on a real camera yet. The daemon, the helper and the example build for ARM64 with a cross compiler; they were run on a PC only.
- On the PC the simulator runs the library inside its own process. It refuses a package that holds code unless the package is signed and the simulator checks signatures (`--license-key`), or it was started with `--allow-unsigned-code` on your own PC.
- Results are boxes. Key points, text, embeddings and masks are not in version 1.
- `wpp_preprocess` on the camera receives a synthetic frame for now: the daemon has no real frame source yet.
