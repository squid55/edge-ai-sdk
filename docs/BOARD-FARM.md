# Board farm link

**A camera board is added as one place** on the desktop farm in `~/board-farm` (10-inch rack, managed PoE switch, USB-UART, labgrid, mini PC host).
No new farm is built.

## Why a camera fits a board farm
- An IP camera is a PoE device by nature. Other boards need a PoE HAT or splitter, but for a camera **one LAN cable covers power and network**, and switching the port off is a power reset.
- The console is UART 3.3V (both Novatek and Eyenix). It uses one more USB-UART adapter of the farm.
- It boots from flash. CI only swaps `aid` and the `.wpk` over NFS, so there is no flashing and one cycle takes 2 to 3 minutes. U-Boot TFTP boot is used only when the whole firmware is tested (the farm already has it).

## Place layout (rack)
| Level | Current plan | Added |
|---|---|---|
| 1U | PoE switch | Port 5 = Novatek camera, port 6 = EN683 camera |
| … | Orin, RPi5+Hailo, Radxa, SiFive | Unchanged |
| 1U | (extra shelf) | 2 camera module boards on 3D-printed brackets. The lenses face a test chart outside the rack (printed photos of pedestrians and vehicles) |
| Bottom | Mini PC + USB hub | The mini PC is the GitHub self-hosted runner + labgrid coordinator + NFS/TFTP + compile service (Docker) |

The **test chart** matters. A camera uses the video that comes in through its sensor, so the numbers are comparable only if it sees the same scene every time. Two A4 sheets (vehicle, pedestrian) go on the wall behind the rack and the lighting is fixed. Video file input is for the PC sim only.

## Software connection
```
GitHub Actions (board.yml, nightly)
  └─ self-hosted runner (mini PC)
       ├─ docker nvt-sdk: make -C camera NVT=1          ← the SDK is mounted from a host path
       ├─ compile service: target=nt98566 → ci.wpk
       ├─ labgrid-client -p nvt-nt98566 lock            ← board shared with people and other jobs
       ├─ pytest tests/board --lg-env tests/board/labgrid.yaml
       │     power.cycle() → console login → copy and start aid from NFS → HTTP smoke (board_smoke.sh) → perf_gate.py
       └─ result artifact + gate against the baseline JSON
```
- `tests/board_smoke.sh` is **the same script** for the PC sim and the board. The result of today's run on the PC is `tests/baselines/pc.json`.
- After the first board measurement, create the baseline with `python tests/perf_gate.py result.txt tests/baselines/nt98566.json --update`.
- When a person uses the board, `labgrid-client lock` also avoids a clash with the nightly CI. The console is `labgrid-client console`.

## Bonus from the other farm boards
Thanks to the vendor-independent structure, the farm boards become test targets for the SDK as they are. This is the same axis as Seyeon Tech having Hailo-15H and Jetson in its line-up.

| Farm board | Toolchain plug-in | Backend | Meaning |
|---|---|---|---|
| RPi5 + Hailo-8L | `ToolchainHailo` (Dataflow Compiler → .hef) | `backend_hailo.c` (HailoRT) | Validates a 20 TOPS class premium line |
| Jetson Orin Nano | `ToolchainTensorRT` (.engine) | The Python daemon as it is (onnx/TensorRT EP) | AI box and bridge products |
| Radxa QCS6490 | QNN/SNPE | Optional | For reference |
| Camera (Novatek, EN683) | The document above | `backend_vendor_ai.c`, `backend_eyenix.c` | The main product |

When the same `.wpk` (only the target differs), the same daemon API and the same `board_smoke.sh` run on five boards, "no vendor lock-in" is not a document but a test that runs every night.

## Additions to the purchase list
| Item | Quantity | Note |
|---|---|---|
| USB-UART (CP2102, 3.3V) | +2 | 2 cameras |
| Short LAN cable | +2 | |
| Camera module bracket (3D print) | 2 | Module board 42×42/38×38 |
| Printed test chart + small LED light | 1 set | Fixed lighting is the key to stable numbers |
| (Optional) HDMI capture | - | Not needed for cameras, they have RTSP |

## Order
1. Get the PC sim baseline (done: `tests/baselines/pc.json`).
2. When farm stage 1 (power, console and boot with the RPi5) is finished, add the Novatek camera on port 5 and fill in the IP and port in `labgrid.yaml`.
3. Run `board.yml` once by manual trigger → baseline JSON → nightly.
4. EN683 board on port 6. Then the Hailo plug-in.
