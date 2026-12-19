# Architecture

Wisecon open AI SDK: a service that lets customers run models they trained on Wisecon cameras (Novatek NPU).
It follows the structure confirmed in the Seyeon Tech FlexWATCH AI SDK (upload → package → daemon → metadata),
and adds what Seyeon cannot do (multiple models, replacement without downtime, quantisation quality report, signing).

```
 Customer PC                  Wisecon compile service (in-house server)      Camera (Novatek SoC)
┌──────────────┐  POST /jobs  ┌────────────────────────────────────┐  .wpk   ┌────────────────────────────────────────┐
│ Train → ONNX │ ───────────▶ │ 1 Check  2 Quantise  3 NPU convert │ ──────▶ │ Web/API: upload, install, start, stop  │
│ wsdk CLI     │ ◀─────────── │ 4 PC sim eval  5 Sign, package     │         │ aid daemon: N models, one proc_id each │
│ (pack/eval/  │  wpk+report  │ Per-customer API keys, job log     │         │ videoproc → NPU → postproc → metadata  │
│  submit/sim) │              └────────────────────────────────────┘         │ Output: WS/SSE JSON, ONVIF M, overlay  │
└──────────────┘                                                             └────────────────────────────────────────┘
```

## Parts and responsibilities

| # | Part | Where | Responsibility | Status |
|---|---|---|---|---|
| 1 | `.wpk` package spec | Common | Model + cfg + labels + post-processing in one file. Hashes, signature, target chip stated | `docs/SPEC-wpk.md`, `wsdk/pkg.py` |
| 2 | Compile service | In-house server (Docker) | ONNX → quantisation → NPU conversion → evaluation report → signing → wpk. Per-customer keys | `wsdk/compile_server.py` (the toolchain is onnx; a place for the Novatek plug-in) |
| 3 | Customer CLI `wsdk` | Customer PC | pack / submit / eval / sim (same behaviour as the camera daemon, on a PC) | `wsdk/pack.py`, `wsdk/eval.py`, `wsdk/daemon.py` (=sim) |
| 4 | Camera daemon `aid` | Camera | Package install and verification, N models running at once, FPS per model, metadata output | PC prototype (Python) + C skeleton `camera/` |
| 5 | Backend | Camera | `vendor_ai` (CNN2.5) / `vendor_ai3` (CNN3.0) / mock (PC) behind the same vtable | `camera/backend.h`, `backend_mock.c`, `backend_vendor_ai.c` |
| 6 | Metadata | Camera → VMS | JSON events (normalised coordinates). ONVIF Profile M conversion is stage 2 | `docs/METADATA.md` |
| 7 | Admin UI | Camera web | Upload, list, start/stop, live, logs | `web/index.html` |

## Camera data flow (Novatek)

```
sensor → videocap → videoproc ─┬─ main stream → videoenc → RTSP
                               ├─ sub stream → videoenc
                               └─ AI path (model input size, NV12/RGB) → [aid] vendor_ai_net_proc(proc_id_k) → post-processing → metadata
                                        ▲ one videoproc output per model (up to N), models of the same size share one
```
Seyeon EN675 has a single AI input plane (UYV), so replacing a model means setting up the video path again and restarting.
Novatek can open several videoproc output paths and each `proc_id` is independent, so paths are opened and closed per model.

## Design decisions that differ from Seyeon

| Decision | Reason |
|---|---|
| Compile service as an in-house server + HTTP API, with a report included | The customer sees the quantisation loss as numbers and decides. Seyeon returns only a bin |
| N models at once, no restart on replacement | The Novatek proc_id structure allows it. LPD→LPR cascade, detection alongside image-quality assistance |
| Package signature (customer key) | Same purpose as Seyeon `PrePostProcess4Decryption` (model protection), done in a standard way |
| Post-processing on the camera only from signed plug-ins | Blocks arbitrary code execution |
| Metadata as JSON with normalised coordinates | Independent of stream resolution, goes straight into a VMS rule engine |

## Stages

1. **PC stage (now)**: spec, compile service (onnx toolchain), CLI, sim daemon, C skeleton. The customer workflow runs end to end on a PC.
2. **Board stage (after the SDK arrives)**: Novatek toolchain plug-in, `backend_vendor_ai.c` implementation, HDAL AI path connection, web server integration. Target: yolov8n 640×384 at 30 fps, 2 models at once.
3. **Product stage**: ONVIF Profile M metadata, rules (intrusion, line, count), customer portal (accounts, job history), signing key management, model delivery by OTA.

## Vendor independence (adding EN683 and others)

When the chip changes, only two files change. The rest (package spec, compile API, daemon admin API, UI, metadata, customer CLI) is common.

| Chip | Compile service plug-in (`wsdk/toolchains.py`) | Camera backend (`camera/backend_*.c`) | Input path |
|---|---|---|---|
| PC (sim) | `ToolchainOnnx`: working | `backend_mock.c`: working | Synthetic frames |
| Novatek NT9856x | `ToolchainNovatek` (`WSDK_TC_NT98566` command) | `backend_vendor_ai.c`: built inside the SDK | videoproc output path, proc_id per model |
| Novatek NT9869x | `ToolchainNovatekAI3` | Same file, `vendor_ai3_*` | Same |
| Eyenix EN683/EN675 | `ToolchainEyenix` (`WSDK_TC_EN683`) | `backend_eyenix.c`: skeleton | UYV plane (1 per size), the method confirmed in the Seyeon firmware |

With the package `manifest.target` (pc, nt98566, en683…) and `backend`, a camera refuses a package that is not for it.
On the customer side, changing only `target=` compiles the same ONNX for several chips.
